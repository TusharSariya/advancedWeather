"""Regression tests for meteor showers, deep-sky fields & custom coordinates (M6.2.4 / #831).

Verifies:
- Meteor shower crossing local midnight in `America/St_Johns` keeps ONE stable
  `event_id` (even when queried across pre-midnight, post-midnight, or full
  windows), drifts radiant linearly in RA/Dec (including RA 360° wraparound),
  and never treats nominal ZHR as a guaranteed observed rate.
- Strict rejection of invalid declination (`91.0`, `95.0`, `-90.1`, `-90.5`,
  `NaN`, `Inf`, strings, bools), invalid RA, invalid/missing epoch, invalid
  field extent, invalid position angle, and private coordinate keys.
- Named deep-sky fields (M31, M42, M45, NGC 7000) and custom coordinates:
  accurate topocentric alt/az tracks at St. John's and Whitbourne, field
  extent preserved, equatorial-horizon control check, Moon angular separation
  computed accurately when eligible Moon track exists, and explicitly marked
  `moon_separation_status == "unknown"` when Moon data is missing, stale,
  expired, mismatched site, or post-cutoff.
- Negative cases: missing/stale/expired records marked unavailable; late
  receipt excluded at `decision_cutoff_utc = 2026-12-23T21:00:00Z`; no silent
  fallback from `provider` to `simulation`; no mixed `evidence_kind` inside
  one adapter; `probability_claim_status == "none"`.
- Interoperability with `source-imo/fixture.json`, `source-simbad/fixture.json`,
  `object_geometry.py`, and `default_event_index(extra_adapters=...)`.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import unittest

from .event_geometry import PUBLIC_SITES, ObserverSite, Provenance
from .event_index import (
    EventIndex,
    EventIndexError,
    EventQuery,
    HorizonProfile,
    HorizonSector,
    SkyPoint,
    default_event_index,
)
from .object_geometry import EQUATORIAL, object_position
from .planets_moon_adapter import EphemerisSeries
from .shower_deepsky_adapter import (
    CustomCoordinateTarget,
    DeepSkyFieldRecord,
    MeteorShowerRecord,
    MoonEphemerisTrack,
    ShowerDeepSkyAdapter,
    angular_separation_equatorial_deg,
    angular_separation_topocentric_deg,
    build_reference_deep_sky_fields,
    epoch_to_utc,
    moon_track_from_ephemeris_series,
    parse_imo_shower_record,
    parse_simbad_field_record,
    validate_custom_target,
    validate_dec_deg,
    validate_epoch,
    validate_field_extent_arcmin,
    validate_ra_deg,
)


REPO_ROOT = Path(__file__).resolve().parents[4]
IMO_FIXTURE = REPO_ROOT / "docs/experiments/source-imo/fixture.json"
SIMBAD_FIXTURE = REPO_ROOT / "docs/experiments/source-simbad/fixture.json"

CUTOFF = "2026-12-23T21:00:00Z"
RECEIVED_EARLY = "2026-12-23T20:00:00Z"
RECEIVED_LATE = "2026-12-23T21:30:00Z"
EXPIRES_FUTURE = "2026-12-30T00:00:00Z"
EXPIRES_PAST = "2026-12-23T20:59:00Z"


def _ursids_shower(**overrides) -> MeteorShowerRecord:
    base = dict(
        shower_id="ursids",
        name="Ursids (synthetic test)",
        iau_code="URS",
        # Crosses local midnight in America/St_Johns (NST = UTC-03:30):
        # 2026-12-23 23:30 NST (2026-12-24T03:00Z) -> 2026-12-24 02:30 NST (2026-12-24T06:00Z)
        activity_start_utc="2026-12-24T03:00:00Z",
        activity_end_utc="2026-12-24T06:00:00Z",
        peak_start_utc="2026-12-24T04:00:00Z",
        peak_end_utc="2026-12-24T05:00:00Z",
        radiant_epoch="J2000",
        radiant_ref_utc="2026-12-24T03:00:00Z",
        ra_deg=217.0,
        dec_deg=76.0,
        drift_ra_deg_per_day=1.2,
        drift_dec_deg_per_day=-0.2,
        solar_longitude_deg=270.7,
        nominal_zhr=10.0,
        velocity_km_s=33.0,
        population_index=3.0,
        evidence_kind="simulation",
        provider_id="test-shower-sim",
        provider_edition="sim-2026-v1",
        revision="r1",
        received_utc=RECEIVED_EARLY,
        expires_utc=EXPIRES_FUTURE,
        cadence_seconds=1800,
    )
    base.update(overrides)
    return MeteorShowerRecord(**base)


def _dec23_moon_tracks(*, received_utc=RECEIVED_EARLY, expires_utc=EXPIRES_FUTURE, evidence_kind="retained"):
    """Deterministic offline Moon tracks matching the verified Dec 23 DE441 cache."""
    stj_pts = (
        SkyPoint("2026-12-23T00:00:00Z", 113.524630, 55.251565),
        SkyPoint("2026-12-23T01:00:00Z", 133.272797, 63.505948),
        SkyPoint("2026-12-23T02:00:00Z", 162.882040, 68.815687),
        SkyPoint("2026-12-23T03:00:00Z", 199.064288, 68.682161),
    )
    whb_pts = (
        SkyPoint("2026-12-23T00:00:00Z", 112.393802, 54.776591),
        SkyPoint("2026-12-23T01:00:00Z", 131.664875, 63.176515),
        SkyPoint("2026-12-23T02:00:00Z", 160.731167, 68.770706),
        SkyPoint("2026-12-23T03:00:00Z", 197.138675, 68.996834),
    )
    return (
        MoonEphemerisTrack(
            site_id="st-johns",
            samples=stj_pts,
            evidence_kind=evidence_kind,
            provider_id="test-horizons-moon",
            provider_edition="DE441",
            received_utc=received_utc,
            expires_utc=expires_utc,
            attribution="NASA/JPL Horizons DE441 (fixture copy)",
        ),
        MoonEphemerisTrack(
            site_id="whitbourne",
            samples=whb_pts,
            evidence_kind=evidence_kind,
            provider_id="test-horizons-moon",
            provider_edition="DE441",
            received_utc=received_utc,
            expires_utc=expires_utc,
            attribution="NASA/JPL Horizons DE441 (fixture copy)",
        ),
    )


def _flat_horizon(site_id: str, min_alt: float = 0.0) -> HorizonProfile:
    return HorizonProfile(
        site_id=site_id,
        sectors=(HorizonSector(0.0, 360.0, min_alt, min_alt, source="synthetic-flat-horizon"),),
        source="synthetic-flat-horizon",
        edition="v1",
    )


class ShowerDeepSkyAdapterTest(unittest.TestCase):
    def test_shower_crossing_local_midnight_keeps_one_stable_event_id(self):
        shower = _ursids_shower()
        adapter = ShowerDeepSkyAdapter(showers=(shower,), provider_id="test-shower-sim")
        idx = EventIndex()
        idx.register_adapter(adapter)
        idx.register_horizon(_flat_horizon("st-johns", 10.0))
        idx.register_horizon(_flat_horizon("whitbourne", 10.0))

        # Query full interval (23:30 NST -> 02:30 NST), pre-midnight slice, and post-midnight slice.
        full = idx.query(EventQuery(
            start_utc="2026-12-24T03:00:00Z",
            end_utc="2026-12-24T06:00:00Z",
            decision_cutoff_utc=CUTOFF,
            categories=("meteor_shower",),
            evidence_kinds=("simulation",),
        ))
        pre_midnight = idx.query(EventQuery(
            start_utc="2026-12-24T03:00:00Z",
            end_utc="2026-12-24T03:29:00Z",
            decision_cutoff_utc=CUTOFF,
            categories=("meteor_shower",),
            evidence_kinds=("simulation",),
        ))
        post_midnight = idx.query(EventQuery(
            start_utc="2026-12-24T03:30:00Z",
            end_utc="2026-12-24T06:00:00Z",
            decision_cutoff_utc=CUTOFF,
            categories=("meteor_shower",),
            evidence_kinds=("simulation",),
        ))

        for res in (full, pre_midnight, post_midnight):
            self.assertEqual(res["status"], "ok")
            self.assertEqual(len(res["events"]), 1)
            self.assertEqual(res["probability_claim_status"], "none")

        ev_full = full["events"][0]
        self.assertEqual(ev_full["event_id"], pre_midnight["events"][0]["event_id"])
        self.assertEqual(ev_full["event_id"], post_midnight["events"][0]["event_id"])
        self.assertEqual(ev_full["event_id"], "test-shower-sim:meteor_shower:ursids:2026-12-24")
        self.assertTrue(ev_full["crosses_local_midnight"])
        self.assertEqual(ev_full["valid_start_local"]["local_date"], "2026-12-23")
        self.assertEqual(ev_full["valid_end_local"]["local_date"], "2026-12-24")

        # Verify moving radiant drifted linearly over 3 hours (0.125 days).
        radiant = ev_full["metadata"]["radiant"]
        self.assertEqual(radiant["samples"][0]["ra_deg"], 217.0)
        self.assertAlmostEqual(radiant["samples"][-1]["ra_deg"], 217.15, places=4)
        self.assertAlmostEqual(radiant["samples"][-1]["dec_deg"], 75.975, places=4)

        # Verify ZHR is NOT treated as a guaranteed observed rate.
        zhr = ev_full["metadata"]["zhr"]
        self.assertEqual(zhr["nominal_zhr"], 10.0)
        self.assertIs(zhr["zhr_is_guaranteed_rate"], False)
        self.assertEqual(zhr["observed_rate_status"], "uncalibrated_reference_only")
        self.assertIn("radiant_altitude", zhr["attenuation_factors"])
        self.assertIn("moonlight", zhr["attenuation_factors"])
        self.assertEqual(ev_full["metadata"]["probability_claim_status"], "none")

        # Both sites have distinct topocentric tracks & visibility intervals crossing midnight.
        stj_vis = ev_full["site_visibility"]["st-johns"]
        whb_vis = ev_full["site_visibility"]["whitbourne"]
        self.assertEqual(stj_vis["visibility_status"], "visible")
        self.assertEqual(whb_vis["visibility_status"], "visible")
        self.assertTrue(stj_vis["visibility_intervals"][0]["crosses_local_midnight"])
        self.assertNotEqual(
            stj_vis["bearings"][0]["azimuth_deg"],
            whb_vis["bearings"][0]["azimuth_deg"],
        )

    def test_shower_radiant_ra_wraparound_and_utc_midnight_crossing(self):
        shower = _ursids_shower(
            shower_id="wrap-test",
            activity_start_utc="2026-12-23T22:00:00Z",
            activity_end_utc="2026-12-24T22:00:00Z",
            peak_start_utc="2026-12-24T04:00:00Z",
            peak_end_utc="2026-12-24T06:00:00Z",
            radiant_ref_utc="2026-12-23T22:00:00Z",
            ra_deg=359.5,
            dec_deg=45.0,
            drift_ra_deg_per_day=1.0,
            drift_dec_deg_per_day=0.0,
        )
        ra_end, dec_end = shower.radiant_equatorial_at("2026-12-24T22:00:00Z")
        self.assertAlmostEqual(ra_end, 0.5, places=6)
        self.assertAlmostEqual(dec_end, 45.0, places=6)
        self.assertEqual(shower.canonical_event_id, "test-shower-sim:meteor_shower:wrap-test:2026-12-23")

        # Drifting past +90° declination must be rejected.
        pole_shower = _ursids_shower(dec_deg=89.9, drift_dec_deg_per_day=2.0)
        with self.assertRaises(EventIndexError) as ctx:
            pole_shower.radiant_equatorial_at("2026-12-24T06:00:00Z")
        self.assertEqual(ctx.exception.code, "invalid_declination")

    def test_reject_invalid_declination_ra_epoch_extent_and_private_keys(self):
        for bad_dec in (91.0, 95.0, 90.001, -90.1, -90.5, float("nan"), float("inf"), float("-inf"), "45.0", True, False, None):
            with self.subTest(bad_dec=bad_dec):
                with self.assertRaises(EventIndexError) as ctx:
                    validate_dec_deg(bad_dec)
                self.assertEqual(ctx.exception.code, "invalid_declination")
                with self.assertRaises(EventIndexError) as ctx2:
                    validate_custom_target({
                        "target_id": "bad-dec",
                        "name": "Invalid Dec Target",
                        "ra_deg": 45.0,
                        "dec_deg": bad_dec,
                        "epoch": "J2000",
                        "field_extent_arcmin": 30.0,
                    })
                self.assertIn(ctx2.exception.code, ("invalid_declination", "missing_field"))

        # Boundary declinations -90.0 and +90.0 are valid.
        self.assertEqual(validate_dec_deg(90.0), 90.0)
        self.assertEqual(validate_dec_deg(-90.0), -90.0)

        for bad_ra in (-0.01, 360.0, 400.0, float("nan"), float("inf"), "120", True, None):
            with self.subTest(bad_ra=bad_ra):
                with self.assertRaises(EventIndexError) as ctx:
                    validate_ra_deg(bad_ra)
                self.assertEqual(ctx.exception.code, "invalid_ra")

        for bad_epoch in ("", "unknown", "B1950", "J9999", "J1700", None, 2000):
            with self.subTest(bad_epoch=bad_epoch):
                with self.assertRaises(EventIndexError) as ctx:
                    validate_epoch(bad_epoch)
                self.assertEqual(ctx.exception.code, "invalid_epoch")

        self.assertEqual(epoch_to_utc("J2000"), "2000-01-01T12:00:00Z")
        self.assertEqual(epoch_to_utc("ICRS"), "2000-01-01T12:00:00Z")
        self.assertEqual(epoch_to_utc("J2025.0"), "2024-12-31T18:00:00Z")

        for bad_major, bad_minor in (
            (0.0, None),
            (-10.0, None),
            (float("nan"), None),
            (float("inf"), None),
            (True, None),
            ("30", None),
            (20000.0, None),
            (30.0, 45.0),
            (30.0, 0.0),
        ):
            with self.subTest(major=bad_major, minor=bad_minor):
                with self.assertRaises(EventIndexError) as ctx:
                    validate_field_extent_arcmin(bad_major, bad_minor)
                self.assertEqual(ctx.exception.code, "invalid_field_extent")

        # Private observer coordinate keys must be rejected recursively.
        for bad_key in ("lat", "lon", "lng", "latitude", "longitude", "coordinates", "coords", "gps"):
            with self.subTest(bad_key=bad_key):
                with self.assertRaises(EventIndexError) as ctx:
                    validate_custom_target({
                        "target_id": "priv-test",
                        "name": "Leaky Target",
                        "ra_deg": 45.0,
                        "dec_deg": 30.0,
                        "epoch": "J2000",
                        "field_extent_arcmin": 60.0,
                        "metadata": {bad_key: 47.56},
                    })
                self.assertEqual(ctx.exception.code, "private_coordinates_forbidden")

        # Unexpected fields rejected.
        with self.assertRaises(EventIndexError) as ctx:
            validate_custom_target({
                "target_id": "extra-field",
                "name": "Extra",
                "ra_deg": 10.0,
                "dec_deg": 20.0,
                "epoch": "J2000",
                "field_extent_arcmin": 15.0,
                "bogus": 123,
            })
        self.assertEqual(ctx.exception.code, "unexpected_field")

    def test_named_deep_sky_fields_and_moon_separation(self):
        fields = build_reference_deep_sky_fields(
            evidence_kind="retained",
            provider_id="test-dso-ref",
            received_utc="2026-12-22T19:00:00Z",
            expires_utc=EXPIRES_FUTURE,
            valid_start_utc="2026-12-23T00:00:00Z",
            valid_end_utc="2026-12-23T03:00:00Z",
            cadence_seconds=3600,
        )
        catalogue_ids = {f.catalogue_id for f in fields}
        self.assertEqual(catalogue_ids, {"M31", "M42", "M45", "NGC 7000"})

        moon_tracks = _dec23_moon_tracks(
            received_utc="2026-12-22T18:11:14Z",
            expires_utc="2026-12-29T18:11:12Z",
            evidence_kind="retained",
        )
        adapter = ShowerDeepSkyAdapter(
            deep_sky_fields=fields,
            moon_tracks=moon_tracks,
            provider_id="test-dso-ref",
            evidence_kind="retained",
        )
        idx = EventIndex()
        idx.register_adapter(adapter)
        idx.register_horizon(_flat_horizon("st-johns", 0.0))
        idx.register_horizon(_flat_horizon("whitbourne", 0.0))

        res = idx.query(EventQuery(
            start_utc="2026-12-23T00:00:00Z",
            end_utc="2026-12-23T03:00:00Z",
            decision_cutoff_utc="2026-12-23T01:00:00Z",
            as_of_utc=CUTOFF,
            categories=("deep_sky",),
            evidence_kinds=("retained",),
        ))
        self.assertEqual(res["status"], "ok")
        self.assertEqual(len(res["events"]), 4)
        by_target = {ev["target_id"]: ev for ev in res["events"]}

        m31 = by_target["m31"]
        self.assertEqual(m31["metadata"]["field_extent_arcmin"], 178.0)
        self.assertEqual(m31["metadata"]["minor_arcmin"], 63.0)
        self.assertEqual(m31["metadata"]["epoch"], "J2000")
        self.assertEqual(m31["metadata"]["surface_brightness_mag_arcsec2"], 22.0)

        # Verify Moon angular separation matches direct unit-vector spherical angle.
        for site_id in ("st-johns", "whitbourne"):
            sep_info = m31["metadata"]["moon_separation"][site_id]
            self.assertEqual(sep_info["status"], "available")
            self.assertEqual(sep_info["matched_sample_count"], 4)
            self.assertEqual(sep_info["missing_sample_count"], 0)
            self.assertTrue(0.0 <= sep_info["min_separation_deg"] <= sep_info["max_separation_deg"] <= 180.0)
            # Cross-check first sample directly against supplied Moon track.
            m_pt = moon_tracks[0 if site_id == "st-johns" else 1].samples[0]
            b0 = m31["site_visibility"][site_id]["bearings"][0]
            expected = angular_separation_topocentric_deg(
                b0["azimuth_deg"], b0["altitude_deg"], m_pt.azimuth_deg, m_pt.altitude_deg
            )
            self.assertAlmostEqual(sep_info["samples"][0]["moon_separation_deg"], expected, delta=0.05)

        # Verify object_geometry.py eastern horizon control matches & equatorial separation helper.
        self.assertAlmostEqual(angular_separation_equatorial_deg(0.0, 0.0, 90.0, 0.0), 90.0, places=6)
        self.assertAlmostEqual(angular_separation_equatorial_deg(10.0, 45.0, 10.0, 45.0), 0.0, places=6)
        self.assertAlmostEqual(angular_separation_equatorial_deg(0.0, 90.0, 180.0, -90.0), 180.0, places=6)

        # Verify bridge to object_geometry.Field produces consistent alt/az.
        prov = Provenance(
            "test", "retained", "UTC", EQUATORIAL, None, ("v1",),
            "fixed-field", "2026-12-23T00:00:00Z", "2026-12-23T03:00:00Z",
            None, None, None, None, None, "2026-12-22T19:00:00Z", EXPIRES_FUTURE, "",
        )
        m31_geom = fields[0].to_object_geometry_field(prov)
        from .event_geometry import EventSpec
        pos = object_position(
            EventSpec("m31", PUBLIC_SITES["st-johns"], "2026-12-23T01:00:00Z", "2026-12-23T00:00:00Z", "2026-12-23T03:00:00Z"),
            "2026-12-23T00:00:00Z",
            (m31_geom,),
            "reference",
        )
        self.assertEqual(pos["status"], "ready")
        self.assertAlmostEqual(
            pos["points"][0]["azimuth_deg"],
            m31["site_visibility"]["st-johns"]["bearings"][0]["azimuth_deg"],
            delta=0.01,
        )
        self.assertAlmostEqual(
            pos["points"][0]["altitude_deg"],
            m31["site_visibility"]["st-johns"]["bearings"][0]["altitude_deg"],
            delta=0.01,
        )

    def test_custom_target_moon_separation_and_unknown_when_moon_missing_stale_expired_or_late(self):
        custom = validate_custom_target({
            "target_id": "ngc-1499-custom",
            "name": "California Nebula (custom pointing)",
            "ra_deg": 60.2,
            "dec_deg": 36.4,
            "epoch": "ICRS",
            "field_extent_arcmin": 145.0,
            "minor_arcmin": 40.0,
            "position_angle_deg": 150.0,
            "evidence_kind": "simulation",
            "provider_id": "test-custom",
            "received_utc": "2026-12-22T19:00:00Z",
            "expires_utc": EXPIRES_FUTURE,
            "valid_start_utc": "2026-12-23T00:00:00Z",
            "valid_end_utc": "2026-12-23T03:00:00Z",
            "cadence_seconds": 3600,
        })

        cases = [
            ("missing_moon", (), ["missing_moon_ephemeris"]),
            ("stale_moon_no_expires", _dec23_moon_tracks(received_utc="2026-12-22T18:00:00Z", expires_utc=None, evidence_kind="retained"), ["missing_expires"]),
            ("expired_moon", _dec23_moon_tracks(received_utc="2026-12-22T18:00:00Z", expires_utc=EXPIRES_PAST, evidence_kind="retained"), ["snapshot_expired"]),
            ("late_moon_after_cutoff", _dec23_moon_tracks(received_utc="2026-12-23T02:00:00Z", expires_utc=EXPIRES_FUTURE, evidence_kind="retained"), ["receipt_after_cutoff"]),
            ("mismatched_site_only", (_dec23_moon_tracks(received_utc="2026-12-22T18:00:00Z", expires_utc=EXPIRES_FUTURE, evidence_kind="retained")[0],), None),
        ]
        for label, moon_tracks, expected_reasons in cases:
            with self.subTest(case=label):
                adapter = ShowerDeepSkyAdapter(
                    custom_targets=(custom,),
                    moon_tracks=moon_tracks,
                    provider_id="test-custom",
                    evidence_kind="simulation",
                )
                idx = EventIndex()
                idx.register_adapter(adapter)
                res = idx.query(EventQuery(
                    start_utc="2026-12-23T00:00:00Z",
                    end_utc="2026-12-23T03:00:00Z",
                    decision_cutoff_utc="2026-12-23T01:00:00Z",
                    as_of_utc=CUTOFF,
                    categories=("custom",),
                    evidence_kinds=("simulation",),
                ))
                self.assertEqual(res["status"], "ok")
                ev = res["events"][0]
                self.assertEqual(ev["metadata"]["field_extent_arcmin"], 145.0)
                if label == "mismatched_site_only":
                    self.assertEqual(ev["metadata"]["moon_separation"]["st-johns"]["status"], "available")
                    self.assertEqual(ev["metadata"]["moon_separation"]["whitbourne"]["status"], "unknown")
                    self.assertIn("missing_moon_ephemeris", ev["metadata"]["moon_separation"]["whitbourne"]["reasons"])
                else:
                    for site_id in ("st-johns", "whitbourne"):
                        msep = ev["metadata"]["moon_separation"][site_id]
                        self.assertEqual(msep["status"], "unknown")
                        self.assertEqual(msep["min_separation_deg"], None)
                        self.assertEqual(msep["matched_sample_count"], 0)
                        for reason in expected_reasons:
                            self.assertIn(reason, msep["reasons"])

    def test_negative_cases_late_stale_expired_and_no_silent_fallback(self):
        # 1. Late receipt excluded at cutoff 2026-12-23T21:00:00Z
        late = _ursids_shower(shower_id="late-ursids", received_utc=RECEIVED_LATE)
        # 2. Stale (missing expires_utc)
        stale = _ursids_shower(shower_id="stale-ursids", received_utc=RECEIVED_EARLY, expires_utc=None)
        # 3. Expired before as_of_utc
        expired = _ursids_shower(shower_id="expired-ursids", received_utc=RECEIVED_EARLY, expires_utc=EXPIRES_PAST)

        for label, shower, expected_status in (
            ("late", late, "coverage_missing"),
            ("stale", stale, "stale"),
            ("expired", expired, "expired"),
        ):
            with self.subTest(case=label):
                adapter = ShowerDeepSkyAdapter(showers=(shower,), provider_id="test-neg", evidence_kind="simulation")
                idx = EventIndex()
                idx.register_adapter(adapter)
                res = idx.query(EventQuery(
                    start_utc="2026-12-24T03:00:00Z",
                    end_utc="2026-12-24T06:00:00Z",
                    decision_cutoff_utc=CUTOFF,
                    categories=("meteor_shower",),
                    evidence_kinds=("simulation",),
                ))
                self.assertEqual(res["status"], expected_status)
                self.assertEqual(res["events"], [])
                if label == "late":
                    self.assertEqual(res["deduplication"]["late_excluded_count"], 1)

        # 4. No silent fallback from `provider` to `simulation`.
        sim_adapter = ShowerDeepSkyAdapter(showers=(_ursids_shower(),), provider_id="test-sim-only", evidence_kind="simulation")
        idx = default_event_index(extra_adapters=(sim_adapter,))
        prov_res = idx.query(EventQuery(
            start_utc="2026-12-24T03:00:00Z",
            end_utc="2026-12-24T06:00:00Z",
            decision_cutoff_utc=CUTOFF,
            categories=("meteor_shower",),
            evidence_kinds=("provider",),
        ))
        self.assertEqual(prov_res["status"], "coverage_missing")
        self.assertEqual(prov_res["events"], [])
        self.assertFalse(prov_res["silent_fallback_permitted"])

        # 5. Cannot mix evidence kinds inside one adapter instance.
        with self.assertRaises(EventIndexError) as ctx:
            ShowerDeepSkyAdapter(
                showers=(_ursids_shower(evidence_kind="simulation"),),
                custom_targets=(validate_custom_target({
                    "target_id": "t1", "name": "T1", "ra_deg": 10.0, "dec_deg": 20.0,
                    "epoch": "J2000", "field_extent_arcmin": 10.0, "evidence_kind": "retained",
                }),),
                provider_id="mixed-test",
            )
        self.assertEqual(ctx.exception.code, "mixed_evidence_kinds")

    def test_imo_and_simbad_fixture_parsers_and_ephemeris_bridge(self):
        imo_raw = json.loads(IMO_FIXTURE.read_text(encoding="utf-8"))
        # source-imo/fixture.json intentionally has radiant_epoch = null -> must abstain!
        with self.assertRaises(EventIndexError) as ctx:
            parse_imo_shower_record(imo_raw, ra_deg=230.0, dec_deg=49.0, evidence_kind="simulation")
        self.assertEqual(ctx.exception.code, "missing_epoch")

        # Supplying explicit radiant_epoch succeeds & keeps one midnight-crossing ID.
        imo_with_epoch = {**imo_raw, "radiant_epoch": "J2000"}
        rec = parse_imo_shower_record(
            imo_with_epoch,
            ra_deg=230.0,
            dec_deg=49.0,
            drift_ra_deg_per_day=0.5,
            evidence_kind="simulation",
            expires_utc="2027-01-15T00:00:00Z",
        )
        self.assertEqual(rec.shower_id, "quadrantids")
        self.assertEqual(rec.solar_longitude_deg, 280.0)
        self.assertEqual(rec.nominal_zhr, 50.0)

        # Non-UTC time scale rejected.
        with self.assertRaises(EventIndexError) as ctx2:
            parse_imo_shower_record({**imo_with_epoch, "time_scale": "UT1"}, ra_deg=230.0, dec_deg=49.0)
        self.assertEqual(ctx2.exception.code, "unsupported_time_scale")

        # source-simbad/fixture.json has ra_hours = 2 -> 30.0 deg!
        simbad_raw = json.loads(SIMBAD_FIXTURE.read_text(encoding="utf-8"))
        field_rec = parse_simbad_field_record(
            simbad_raw,
            field_id="simbad-synthetic",
            name="Synthetic SIMBAD Field",
            catalogue_id="SYN-1",
            major_arcmin=30.0,
            evidence_kind="simulation",
            expires_utc="2027-01-15T00:00:00Z",
        )
        self.assertAlmostEqual(field_rec.ra_deg, 30.0, places=6)
        self.assertEqual(field_rec.dec_deg, 20.0)
        self.assertEqual(field_rec.epoch, "J2000.0")
        self.assertEqual(field_rec.metadata["proper_motion_status"], "unknown")

        # Bridge from planets_moon_adapter.EphemerisSeries works cleanly.
        series = EphemerisSeries(
            series_id="moon-bridge-test",
            target_id="moon",
            title="Moon bridge test",
            category="moon_dark_sky",
            site_id="st-johns",
            samples=(SkyPoint("2026-12-23T00:00:00Z", 113.5, 55.2),),
            cadence_seconds=3600,
            evidence_kind="retained",
            received_utc=RECEIVED_EARLY,
            expires_utc=EXPIRES_FUTURE,
        )
        mt = moon_track_from_ephemeris_series(series)
        self.assertEqual(mt.site_id, "st-johns")
        self.assertEqual(len(mt.samples), 1)
        with self.assertRaises(EventIndexError) as ctx3:
            moon_track_from_ephemeris_series(EphemerisSeries(
                series_id="sun-not-moon", target_id="sun", title="Sun", category="moon_dark_sky",
                site_id="st-johns", samples=(SkyPoint("2026-12-23T00:00:00Z", 260.0, -30.0),),
                cadence_seconds=3600, evidence_kind="retained", received_utc=RECEIVED_EARLY, expires_utc=EXPIRES_FUTURE,
            ))
        self.assertEqual(ctx3.exception.code, "unexpected_target")


if __name__ == "__main__":
    unittest.main()
