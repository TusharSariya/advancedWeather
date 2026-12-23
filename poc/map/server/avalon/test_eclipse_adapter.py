"""Regression tests for Avalon solar & lunar eclipse EventAdapter (M6.2.3 / #830)."""

from __future__ import annotations

from dataclasses import replace
import unittest

from .eclipse_adapter import (
    ADAPTER_VERSION,
    ContactPoint,
    EclipseAdapter,
    EclipseProvenance,
    LunarEclipseRecord,
    SolarBesselianElements,
    SolarEclipseRecord,
    SolarSiteCircumstances,
    build_synthetic_eclipse_adapter,
    lunar_record_from_eclipse_geometry,
    register_eclipse_adapter,
    solar_record_from_eclipse_geometry,
    solar_safety_notice,
    solve_solar_besselian,
)
from .eclipse_geometry import LunarPhases, MoonTrack, SolarTrack, TimedAngle
from .event_geometry import FRAME, ObserverSite, PUBLIC_SITES, Provenance, utc
from .event_index import (
    CoverageSpan,
    EventAdapter,
    EventIndex,
    EventIndexError,
    EventQuery,
    HorizonProfile,
    HorizonSector,
    SkyPoint,
)


def _prov(
    *,
    provider_id: str = "test-eclipse-prov",
    evidence_kind: str = "simulation",
    revision: str = "r1",
    revision_seq: int = 1,
    release_utc: str | None = "2026-12-23T19:50:00Z",
    received_utc: str | None = "2026-12-23T20:00:00Z",
    expires_utc: str | None = "2027-12-23T00:00:00Z",
    limb_model: str | None = "round-disc-synthetic",
) -> EclipseProvenance:
    return EclipseProvenance(
        provider_id=provider_id,
        provider_edition="test-ed-1",
        revision=revision,
        revision_seq=revision_seq,
        evidence_kind=evidence_kind,
        release_utc=release_utc,
        received_utc=received_utc,
        expires_utc=expires_utc,
        delta_t_seconds=69.2,
        native_time_scale="UTC",
        limb_model=limb_model,
        attribution="Synthetic M6.2.3 unit test fixture",
    )


def _synthetic_besselian(
    *,
    l2_const: float = -0.015,
    global_type: str = "total",
    y0: float = 0.0,
) -> SolarBesselianElements:
    """Create simple synthetic linear Besselian elements centered over St. John's.

    At t=0 (18:00:00Z), mu=52.71 deg makes local hour angle H=0 at lon=-52.71 deg
    (St. John's). Setting y0 near rho_sin(phi')*cos(d) - rho_cos(phi')*sin(d)
    places the shadow axis directly across the synthetic centerline site.
    """
    return SolarBesselianElements(
        event_id="synth-bess-eclipse",
        t0_utc="2026-08-12T18:00:00Z",
        valid_start_utc="2026-08-12T15:00:00Z",
        valid_end_utc="2026-08-12T21:00:00Z",
        x=(0.0, 0.50),
        y=(y0, 0.0),
        d_deg=(15.0,),
        l1=(0.54,),
        l2=(l2_const,),
        mu_deg=(52.71, 15.0),
        tan_f1=0.0046,
        tan_f2=0.0046,
        delta_t_seconds=0.0,
        global_type=global_type,
        precision_seconds=0.01,
        contact_uncertainty_seconds=0.5,
        limb_model="round-disc-synthetic",
    )


class EclipseAdapterTest(unittest.TestCase):
    def test_protocol_and_partial_site_inherits_no_totality(self):
        adapter = build_synthetic_eclipse_adapter()
        self.assertIsInstance(adapter, EventAdapter)
        index = register_eclipse_adapter(
            EventIndex(registered_sites={
                **PUBLIC_SITES,
                "synthetic-totality-site": ObserverSite("synthetic-totality-site", 64.15, -21.95, 20, "WGS84 ellipsoid"),
            }),
            adapter,
        )

        res = index.query(EventQuery(
            start_utc="2026-08-12T00:00:00Z",
            end_utc="2026-08-13T00:00:00Z",
            decision_cutoff_utc="2026-08-01T00:00:00Z",
            categories=("eclipse",),
            site_ids=("synthetic-totality-site", "st-johns", "whitbourne"),
            evidence_kinds=("simulation",),
        ))
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["probability_claim_status"], "none")
        self.assertFalse(res["silent_fallback_permitted"])
        self.assertEqual(len(res["events"]), 1)

        ev = res["events"][0]
        self.assertEqual(ev["evidence_kind"], "simulation")
        meta = ev["metadata"]["eclipse"]
        self.assertEqual(meta["adapter_version"], ADAPTER_VERSION)
        self.assertEqual(meta["eclipse_kind"], "solar")
        self.assertEqual(meta["global_phase"], "total")
        self.assertTrue(meta["distant_event"])
        self.assertFalse(meta["weather_required"])

        # Mandatory NASA safety notice at global scope
        g_notice = meta["safety_notice"]
        self.assertTrue(g_notice["required"])
        self.assertEqual(g_notice["iso_filter_standard"], "ISO 12312-2")
        self.assertIn("NASA", g_notice["source"])
        self.assertFalse(g_notice["naked_eye_safe_during_event"])

        # Site inside totality path gets C1/C2/MAX/C3/C4
        tot = meta["sites"]["synthetic-totality-site"]
        self.assertEqual(tot["phase"], "total")
        self.assertTrue(tot["has_totality"])
        self.assertFalse(tot["has_annularity"])
        self.assertIsNotNone(tot["contacts"]["C2"])
        self.assertIsNotNone(tot["contacts"]["C3"])
        self.assertEqual(tot["contacts"]["C2"]["utc"], "2026-08-12T17:48:03.25Z")
        self.assertEqual(tot["contacts"]["C2"]["precision_seconds"], 0.01)
        self.assertEqual(tot["safety_notice"]["naked_eye_safe_during_event"], "totality_only_c2_to_c3")
        self.assertFalse(tot["safety_notice"]["partial_phases_safe"])

        # Partial sites (St. John's & Whitbourne) MUST NEVER inherit totality!
        for site_id in ("st-johns", "whitbourne"):
            partial = meta["sites"][site_id]
            self.assertEqual(partial["phase"], "partial")
            self.assertFalse(partial["has_totality"])
            self.assertFalse(partial["has_annularity"])
            self.assertIsNone(partial["contacts"]["C2"])
            self.assertIsNone(partial["contacts"]["C3"])
            self.assertIsNone(partial["central_duration_seconds"])
            self.assertIsNotNone(partial["contacts"]["C1"])
            self.assertIsNotNone(partial["contacts"]["MAX"])
            self.assertIsNotNone(partial["contacts"]["C4"])
            # Verbatim trailing zeros preserved!
            if site_id == "st-johns":
                self.assertEqual(partial["contacts"]["C1"]["utc"], "2026-08-12T16:50:05.30Z")
                self.assertEqual(partial["contacts"]["C4"]["utc"], "2026-08-12T18:36:11.60Z")
            # Mandatory NASA safety notice explicitly forbids naked-eye viewing at partial site
            s_notice = partial["safety_notice"]
            self.assertTrue(s_notice["required"])
            self.assertFalse(s_notice["naked_eye_safe_during_event"])
            self.assertFalse(s_notice["partial_phases_safe"])
            self.assertIn("NO totality", s_notice["message"])
            self.assertEqual(s_notice["iso_filter_standard"], "ISO 12312-2")

    def test_partial_site_rejects_central_contacts_and_duration(self):
        with self.assertRaises(EventIndexError) as ctx:
            SolarSiteCircumstances(
                event_id="bad-partial",
                site_id="st-johns",
                phase="partial",
                contacts={"C2": ContactPoint("C2", "2026-08-12T17:48:00Z")},
            )
        self.assertEqual(ctx.exception.code, "partial_site_cannot_have_central_contacts")

        with self.assertRaises(EventIndexError) as ctx2:
            SolarSiteCircumstances(
                event_id="bad-partial-dur",
                site_id="st-johns",
                phase="partial",
                central_duration_seconds=10.0,
            )
        self.assertEqual(ctx2.exception.code, "partial_site_cannot_have_central_duration")

        with self.assertRaises(EventIndexError) as ctx3:
            SolarSiteCircumstances(
                event_id="bad-none",
                site_id="st-johns",
                phase="none",
                contacts={"C1": ContactPoint("C1", "2026-08-12T16:45:00Z")},
            )
        self.assertEqual(ctx3.exception.code, "none_site_cannot_have_contacts")

    def test_besselian_solver_total_partial_annular_and_none(self):
        st_johns = PUBLIC_SITES["st-johns"]
        # Exact eta at St. John's (lat=47.56, lon=-52.71, h=50m, d=15deg, H=0)
        import math
        from .eclipse_adapter import _geocentric_observer
        rho_sin, rho_cos = _geocentric_observer(st_johns)
        y_center = rho_sin * math.cos(math.radians(15.0)) - rho_cos * math.sin(math.radians(15.0))

        total_el = _synthetic_besselian(l2_const=-0.015, global_type="total", y0=y_center)
        tot = solve_solar_besselian(total_el, st_johns)
        self.assertEqual(tot.phase, "total")
        self.assertTrue(tot.has_totality)
        self.assertFalse(tot.has_annularity)
        self.assertIn("C2", tot.contacts)
        self.assertIn("C3", tot.contacts)
        self.assertGreater(tot.magnitude, 1.0)
        self.assertAlmostEqual(tot.obscuration_fraction, 1.0, places=5)
        self.assertGreater(tot.central_duration_seconds, 0.0)
        self.assertAlmostEqual(tot.contacts["MAX"].azimuth_deg, 180.0, delta=0.5)
        self.assertAlmostEqual(tot.contacts["MAX"].altitude_deg, 90.0 - (47.56 - 15.0), delta=0.2)
        self.assertEqual(tot.contacts["MAX"].precision_seconds, 0.01)

        # Shift shadow slightly north so St. John's is strictly partial (|L2| < delta < L1)
        partial_el = _synthetic_besselian(l2_const=-0.015, global_type="total", y0=y_center + 0.15)
        part = solve_solar_besselian(partial_el, st_johns)
        self.assertEqual(part.phase, "partial")
        self.assertFalse(part.has_totality)
        self.assertNotIn("C2", part.contacts)
        self.assertNotIn("C3", part.contacts)
        self.assertIsNone(part.central_duration_seconds)
        self.assertGreater(part.magnitude, 0.0)
        self.assertLess(part.magnitude, 1.0)
        self.assertGreater(part.obscuration_fraction, 0.0)
        self.assertLess(part.obscuration_fraction, 1.0)

        # Annular cone (l2 > 0)
        annular_el = _synthetic_besselian(l2_const=0.020, global_type="annular", y0=y_center)
        ann = solve_solar_besselian(annular_el, st_johns)
        self.assertEqual(ann.phase, "annular")
        self.assertFalse(ann.has_totality)
        self.assertTrue(ann.has_annularity)
        self.assertLess(ann.magnitude, 1.0)
        self.assertIn("C2", ann.contacts)
        self.assertIn("C3", ann.contacts)
        self.assertFalse(solar_safety_notice(ann.phase)["naked_eye_safe_during_event"])

        # Far shadow axis -> no eclipse at St. John's
        miss_el = _synthetic_besselian(l2_const=-0.015, global_type="total", y0=y_center + 0.90)
        miss = solve_solar_besselian(miss_el, st_johns)
        self.assertEqual(miss.phase, "none")
        self.assertEqual(miss.contacts, {})
        self.assertEqual(miss.obscuration_fraction, 0.0)

        # Brief central totality narrower than sample_step_seconds (30s)
        # With x_rate = 0.50/hr and |L2| ≈ 0.002 + zeta*0.0046 ≈ 0.0058 -> duration ~83s;
        # use wider sample_step_seconds=300s to test bracket fallback.
        coarse_el = replace(total_el, sample_step_seconds=300.0)
        coarse_tot = solve_solar_besselian(coarse_el, st_johns)
        self.assertEqual(coarse_tot.phase, "total")
        self.assertIn("C2", coarse_tot.contacts)
        self.assertIn("C3", coarse_tot.contacts)

    def test_lunar_eclipse_clipped_at_local_moonset_and_precision_retained(self):
        adapter = build_synthetic_eclipse_adapter()
        sj = adapter.site_circumstances(
            "synthetic-lunar-2027-02-20",
            "st-johns",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
        )
        self.assertEqual(sj["status"], "visible_clipped")
        self.assertEqual(sj["horizon_status"], "crosses_horizon")
        self.assertTrue(sj["clipped_at_moonset"])
        self.assertFalse(sj["clipped_at_moonrise"])
        self.assertEqual(sj["moonset_utc"], "2027-02-20T11:00:00Z")
        self.assertEqual(len(sj["visible_intervals"]), 1)
        vi = sj["visible_intervals"][0]
        self.assertEqual(vi["start_utc"], "2027-02-20T08:15:10.4Z")
        self.assertEqual(vi["end_utc"], "2027-02-20T11:00:00Z")
        self.assertTrue(vi["clipped_at_moonset"])
        self.assertEqual(vi["start_local"]["zone"], "NST")
        self.assertEqual(vi["start_local"]["offset"], "-03:30")
        self.assertEqual(sj["display_timezone"], "America/St_Johns")

        # Post-moonset contacts retained verbatim with precision and marked invisible!
        self.assertTrue(sj["contacts"]["P1"]["visible"])
        self.assertEqual(sj["contacts"]["P1"]["utc"], "2027-02-20T08:15:10.40Z")
        self.assertEqual(sj["contacts"]["P1"]["precision_seconds"], 0.01)
        self.assertEqual(sj["contacts"]["P1"]["local"]["local_iso_verbatim"], "2027-02-20T04:45:10.40-03:30")
        for after_code, expected_utc in (
            ("U3", "2027-02-20T11:34:54.50Z"),
            ("U4", "2027-02-20T12:41:37.20Z"),
            ("P4", "2027-02-20T13:44:49.60Z"),
        ):
            cp = sj["contacts"][after_code]
            self.assertEqual(cp["utc"], expected_utc)
            self.assertEqual(cp["precision_seconds"], 0.01)
            self.assertFalse(cp["visible"])
            self.assertEqual(cp["visibility_reason"], "after_moonset")

        # Totality phase clipped at moonset: U2 (10:25:05.50) to moonset (11:00:00)
        tot_vis = sj["phase_visibility"]["total"]
        self.assertTrue(tot_vis["clipped_at_moonset"])
        self.assertAlmostEqual(tot_vis["visible_duration_seconds"], 2094.5, places=3)
        self.assertGreater(tot_vis["total_duration_seconds"], tot_vis["visible_duration_seconds"])

        # Whitbourne sets later (11:03:45Z) -> longer visible window than St. John's!
        wb = adapter.site_circumstances(
            "synthetic-lunar-2027-02-20",
            "whitbourne",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
        )
        self.assertEqual(wb["moonset_utc"], "2027-02-20T11:03:45Z")
        self.assertGreater(
            wb["visible_intervals"][0]["duration_seconds"],
            sj["visible_intervals"][0]["duration_seconds"],
        )

    def test_lunar_moonrise_clipping_terrain_and_midnight_crossing(self):
        adapter = EclipseAdapter(provider_id="lunar-edge-sim", evidence_kind="simulation")
        prov = _prov(provider_id="lunar-edge-sim", evidence_kind="simulation")
        rec = LunarEclipseRecord(
            event_id="synth-lunar-midnight",
            title="Synthetic lunar eclipse crossing midnight NST",
            global_phase="partial",
            valid_start_utc="2027-03-01T01:00:00Z",
            valid_end_utc="2027-03-01T06:00:00Z",
            provenance=prov,
            contacts={
                "P1": ContactPoint("P1", "2027-03-01T01:30:00.125Z", precision_seconds=0.001),
                "U1": ContactPoint("U1", "2027-03-01T02:30:00.500Z", precision_seconds=0.001),
                "MAX": ContactPoint("MAX", "2027-03-01T03:45:00.000Z", precision_seconds=0.001),
                "U4": ContactPoint("U4", "2027-03-01T05:00:00.750Z", precision_seconds=0.001),
                "P4": ContactPoint("P4", "2027-03-01T05:30:00.000Z", precision_seconds=0.001),
            },
            # Explicit moonrise only for st-johns; whitbourne intentionally missing!
            site_moon_events={
                "st-johns": {"moonrise_utc": "2027-03-01T02:15:30.25Z"},
            },
        )
        adapter.add_record(rec)

        sj = adapter.site_circumstances("synth-lunar-midnight", "st-johns", decision_cutoff_utc="2026-12-23T21:00:00Z")
        self.assertEqual(sj["status"], "visible_clipped")
        self.assertTrue(sj["clipped_at_moonrise"])
        self.assertFalse(sj["clipped_at_moonset"])
        self.assertFalse(sj["contacts"]["P1"]["visible"])
        self.assertEqual(sj["contacts"]["P1"]["visibility_reason"], "before_moonrise")
        self.assertEqual(sj["contacts"]["P1"]["utc"], "2027-03-01T01:30:00.125Z")
        self.assertTrue(sj["contacts"]["U1"]["visible"])
        # 2027-03-01T02:15:30.25Z is 2027-02-28T22:45:30.25-03:30; end 05:30Z is 2027-03-01T02:00-03:30
        self.assertTrue(sj["visible_intervals"][0]["crosses_local_midnight"])

        # Whitbourne has NO track or moonrise -> MUST stay unknown (never borrows St. John's!)
        wb = adapter.site_circumstances("synth-lunar-midnight", "whitbourne", decision_cutoff_utc="2026-12-23T21:00:00Z")
        self.assertEqual(wb["status"], "unknown")
        self.assertEqual(wb["horizon_status"], "unknown")
        self.assertEqual(wb["visible_intervals"], [])
        self.assertIn("missing_site_moon_track_and_moonset", wb["missing_reasons"])
        self.assertIsNone(wb["contacts"]["P1"]["visible"])
        self.assertEqual(wb["contacts"]["P1"]["visibility_reason"], "horizon_unknown")

        # Terrain HorizonProfile obstructing low-altitude Moon
        terrain_adapter = EclipseAdapter(
            provider_id="lunar-terrain-sim",
            evidence_kind="simulation",
            horizons={
                "st-johns": HorizonProfile(
                    site_id="st-johns",
                    sectors=(HorizonSector(0.0, 360.0, 10.0, 10.0, source="synthetic-dem"),),
                    source="synthetic-dem",
                )
            },
        )
        terrain_rec = replace(
            rec,
            event_id="synth-lunar-terrain",
            site_moon_events={},
            moon_tracks={
                "st-johns": (
                    SkyPoint("2027-03-01T01:00:00Z", 120.0, 5.0),
                    SkyPoint("2027-03-01T03:00:00Z", 140.0, 15.0),
                    SkyPoint("2027-03-01T06:00:00Z", 170.0, 20.0),
                ),
            },
        )
        terrain_adapter.add_record(terrain_rec)
        tr = terrain_adapter.site_circumstances("synth-lunar-terrain", "st-johns", decision_cutoff_utc="2026-12-23T21:00:00Z")
        self.assertFalse(tr["contacts"]["P1"]["visible"])
        self.assertEqual(tr["contacts"]["P1"]["visibility_reason"], "terrain_obstructed")
        self.assertTrue(tr["contacts"]["MAX"]["visible"])

    def test_lunar_below_horizon_and_uncertainty_band(self):
        adapter = EclipseAdapter(provider_id="lunar-neg-sim", evidence_kind="simulation")
        prov = _prov(provider_id="lunar-neg-sim", evidence_kind="simulation")
        rec = LunarEclipseRecord(
            event_id="synth-lunar-unc",
            title="Synthetic lunar uncertainty test",
            global_phase="total",
            valid_start_utc="2027-04-01T00:00:00Z",
            valid_end_utc="2027-04-01T02:00:00Z",
            provenance=prov,
            altitude_uncertainty_deg=0.5,
            contacts={
                "U1": ContactPoint("U1", "2027-04-01T00:30:00Z"),
                "MAX": ContactPoint("MAX", "2027-04-01T01:00:00Z"),
                "U4": ContactPoint("U4", "2027-04-01T01:30:00Z"),
            },
            moon_tracks={
                "st-johns": (
                    SkyPoint("2027-04-01T00:00:00Z", 90.0, -5.0),
                    SkyPoint("2027-04-01T02:00:00Z", 110.0, -10.0),
                ),
                "whitbourne": (
                    SkyPoint("2027-04-01T00:00:00Z", 90.0, 0.2),
                    SkyPoint("2027-04-01T02:00:00Z", 110.0, 0.2),
                ),
            },
        )
        adapter.add_record(rec)
        sj = adapter.site_circumstances("synth-lunar-unc", "st-johns", decision_cutoff_utc="2026-12-23T21:00:00Z")
        self.assertEqual(sj["status"], "not_visible")
        self.assertEqual(sj["horizon_status"], "below_horizon")
        self.assertEqual(sj["visible_intervals"], [])
        self.assertFalse(sj["contacts"]["MAX"]["visible"])

        wb = adapter.site_circumstances("synth-lunar-unc", "whitbourne", decision_cutoff_utc="2026-12-23T21:00:00Z")
        self.assertIsNone(wb["contacts"]["MAX"]["visible"])
        self.assertEqual(wb["contacts"]["MAX"]["visibility_reason"], "below_horizon_uncertainty")

    def test_missing_stale_expired_late_and_no_silent_fallback(self):
        # 1. Empty provider adapter at replay cutoff 2026-12-23T21:00Z -> coverage_missing
        empty_prov = EclipseAdapter(provider_id="empty-provider", evidence_kind="provider")
        idx = register_eclipse_adapter(EventIndex(), empty_prov)
        idx.register_adapter(build_synthetic_eclipse_adapter())
        res_missing = idx.query(EventQuery(
            start_utc="2026-08-12T00:00:00Z",
            end_utc="2026-08-13T00:00:00Z",
            decision_cutoff_utc="2026-08-01T00:00:00Z",
            categories=("eclipse",),
            evidence_kinds=("provider",),
        ))
        self.assertEqual(res_missing["status"], "coverage_missing")
        self.assertEqual(res_missing["events"], [])
        self.assertFalse(res_missing["silent_fallback_permitted"])

        # Replay cutoff 2026-12-23T21:00:00Z negative check (no eclipse during Dec 23-24 window)
        res_dec23 = idx.query(EventQuery(
            start_utc="2026-12-23T21:00:00Z",
            end_utc="2026-12-24T21:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            categories=("eclipse",),
            evidence_kinds=("provider",),
        ))
        self.assertEqual(res_dec23["status"], "coverage_missing")
        self.assertEqual(res_dec23["events"], [])

        # 2. Missing site isolation: Site A total present, whitbourne absent
        iso_adapter = EclipseAdapter(provider_id="iso-prov", evidence_kind="provider")
        iso_rec = SolarEclipseRecord(
            event_id="iso-solar",
            title="Isolation test total eclipse",
            global_phase="total",
            valid_start_utc="2027-08-02T09:00:00Z",
            valid_end_utc="2027-08-02T12:00:00Z",
            provenance=_prov(provider_id="iso-prov", evidence_kind="provider"),
            site_circumstances={
                "st-johns": SolarSiteCircumstances(
                    event_id="iso-solar",
                    site_id="st-johns",
                    phase="total",
                    contacts={
                        "C1": ContactPoint("C1", "2027-08-02T09:10:00Z"),
                        "C2": ContactPoint("C2", "2027-08-02T10:00:00Z"),
                        "C3": ContactPoint("C3", "2027-08-02T10:04:00Z"),
                        "C4": ContactPoint("C4", "2027-08-02T11:00:00Z"),
                    },
                    height_m=50,
                    height_datum="WGS84 ellipsoid",
                ),
            },
        )
        iso_adapter.add_record(iso_rec)
        wb_missing = iso_adapter.site_circumstances("iso-solar", "whitbourne", decision_cutoff_utc="2026-12-23T21:00:00Z")
        self.assertEqual(wb_missing["status"], "unknown")
        self.assertEqual(wb_missing["phase"], "unknown")
        self.assertFalse(wb_missing["has_totality"])
        self.assertEqual(wb_missing["contacts"], {})
        self.assertIn("missing_site_circumstances", wb_missing["missing_reasons"])
        self.assertTrue(wb_missing["safety_notice"]["required"])

        # 3. Evidence-kind mixing MUST raise
        with self.assertRaises(EventIndexError) as ctx_mix:
            iso_adapter.add_record(replace(
                iso_rec,
                provenance=_prov(provider_id="iso-prov", evidence_kind="simulation"),
            ))
        self.assertEqual(ctx_mix.exception.code, "evidence_kind_mismatch")

        # 4. Elevation mismatch MUST return unavailable
        elev_rec = replace(
            iso_rec,
            event_id="elev-mismatch",
            site_circumstances={
                "st-johns": SolarSiteCircumstances(
                    event_id="elev-mismatch",
                    site_id="st-johns",
                    phase="partial",
                    contacts={"C1": ContactPoint("C1", "2027-08-02T09:10:00Z")},
                    height_m=99.0,
                    height_datum="WGS84 ellipsoid",
                ),
            },
        )
        iso_adapter.add_record(elev_rec)
        elev_out = iso_adapter.site_circumstances("elev-mismatch", "st-johns", decision_cutoff_utc="2026-12-23T21:00:00Z")
        self.assertEqual(elev_out["status"], "unavailable")
        self.assertIn("observer_elevation_or_datum_mismatch", elev_out["missing_reasons"])

        # 5. Late edition excluded at cutoff; stale/expired reported explicitly
        ed_adapter = EclipseAdapter(provider_id="ed-prov", evidence_kind="provider")
        ed_v1 = replace(
            iso_rec,
            event_id="ed-solar",
            site_circumstances={
                "st-johns": replace(iso_rec.site_circumstances["st-johns"], event_id="ed-solar"),
            },
            provenance=_prov(
                provider_id="ed-prov",
                evidence_kind="provider",
                revision="r1",
                revision_seq=1,
                release_utc="2026-12-23T19:00:00Z",
                received_utc="2026-12-23T20:00:00Z",
                expires_utc="2027-09-01T00:00:00Z",
            ),
        )
        ed_v2_late = replace(
            ed_v1,
            provenance=_prov(
                provider_id="ed-prov",
                evidence_kind="provider",
                revision="r2-late",
                revision_seq=2,
                release_utc="2026-12-23T21:05:00Z",
                received_utc="2026-12-23T21:10:00Z",
                expires_utc="2027-09-01T00:00:00Z",
            ),
        )
        ed_stale = replace(
            ed_v1,
            event_id="ed-stale",
            site_circumstances={
                "st-johns": replace(iso_rec.site_circumstances["st-johns"], event_id="ed-stale"),
            },
            provenance=_prov(
                provider_id="ed-prov",
                evidence_kind="provider",
                revision="r-stale",
                expires_utc=None,
            ),
        )
        ed_expired = replace(
            ed_v1,
            event_id="ed-expired",
            site_circumstances={
                "st-johns": replace(iso_rec.site_circumstances["st-johns"], event_id="ed-expired"),
            },
            provenance=_prov(
                provider_id="ed-prov",
                evidence_kind="provider",
                revision="r-exp",
                expires_utc="2026-12-23T20:30:00Z",
            ),
        )
        for r in (ed_v1, ed_v2_late, ed_stale, ed_expired):
            ed_adapter.add_record(r)

        picked = ed_adapter.site_circumstances("ed-solar", "st-johns", decision_cutoff_utc="2026-12-23T21:00:00Z")
        self.assertEqual(picked["status"], "ok")
        self.assertEqual(picked["revision"], "r1")
        self.assertEqual(picked["excluded_editions"], [{"revision": "r2-late", "reason": "receipt_after_cutoff"}])

        stale_out = ed_adapter.site_circumstances("ed-stale", "st-johns", decision_cutoff_utc="2026-12-23T21:00:00Z")
        self.assertEqual(stale_out["status"], "stale")
        self.assertEqual(stale_out["reason"], "missing_expires")

        exp_out = ed_adapter.site_circumstances("ed-expired", "st-johns", decision_cutoff_utc="2026-12-23T21:00:00Z")
        self.assertEqual(exp_out["status"], "expired")
        self.assertEqual(exp_out["reason"], "snapshot_expired")

        # 6. Naive timestamp rejected
        with self.assertRaises(EventIndexError) as ctx_naive:
            ContactPoint("C1", "2026-08-12T17:00:00")
        self.assertEqual(ctx_naive.exception.code, "missing_or_invalid_offset")

    def test_bridge_from_eclipse_geometry_m5(self):
        start = "2026-12-24T17:58:00Z"
        end = "2026-12-24T18:06:00Z"
        times = (start, "2026-12-24T17:59:00Z", *(f"2026-12-24T18:{m:02d}:00Z" for m in range(7)))
        geom_prov = lambda support, cadence=None: Provenance(
            "simulation", "synthetic", "UTC", FRAME, None, ("fixture",),
            support, start, end, cadence, "fixture bounds", None, None,
            "2026-12-22T00:00:00Z", "2026-12-22T00:01:00Z", None, "synthetic",
        )
        sj_track = SolarTrack(
            "m5-solar", PUBLIC_SITES["st-johns"], 0.25, 0.375,
            tuple(TimedAngle(t, v) for t, v in zip(times, (0.875, 0.625, 0.375, 0.125, 0.0625, 0.125, 0.375, 0.625, 0.875))),
            1, geom_prov("solar-disc-linear", 60),
        )
        wb_track = SolarTrack(
            "m5-solar", PUBLIC_SITES["whitbourne"], 0.25, 0.375,
            tuple(TimedAngle(t, v) for t, v in zip(times, (0.875, 0.625, 0.375, 0.25, 0.1875, 0.25, 0.375, 0.625, 0.875))),
            1, geom_prov("solar-disc-linear", 60),
        )
        prov = _prov(provider_id="m5-bridge", evidence_kind="simulation")
        s_rec = solar_record_from_eclipse_geometry(
            "m5-solar-bridge", "M5 Solar Bridge",
            {"st-johns": sj_track, "whitbourne": wb_track},
            prov, now=utc("2026-12-23T03:00:00Z"), cutoff_utc="2026-12-23T01:00:00Z",
        )
        adapter = EclipseAdapter(provider_id="m5-bridge", evidence_kind="simulation")
        adapter.add_record(s_rec)
        sj = adapter.site_circumstances("m5-solar-bridge", "st-johns", decision_cutoff_utc="2026-12-23T21:00:00Z")
        wb = adapter.site_circumstances("m5-solar-bridge", "whitbourne", decision_cutoff_utc="2026-12-23T21:00:00Z")
        self.assertEqual(sj["phase"], "total")
        self.assertTrue(sj["has_totality"])
        self.assertEqual(wb["phase"], "partial")
        self.assertFalse(wb["has_totality"])
        self.assertIsNone(wb["contacts"]["C2"])
        self.assertIsNone(wb["contacts"]["C3"])
        self.assertTrue(wb["safety_notice"]["required"])

        phases = LunarPhases("m5-lunar", {
            "penumbral": (times[1], times[-2]),
            "partial": (times[2], times[-3]),
            "total": (times[3], times[-4]),
        }, 1, geom_prov("lunar-phase-contacts"))
        moons = {
            "st-johns": MoonTrack(PUBLIC_SITES["st-johns"], tuple(TimedAngle(t, -4) for t in times), 0.2, geom_prov("lunar-altitude-linear", 60)),
            "whitbourne": MoonTrack(PUBLIC_SITES["whitbourne"], tuple(TimedAngle(t, v) for t, v in zip(times, (-4, -4, -4, -2, -1, 1, 2, 3, 4))), 0.2, geom_prov("lunar-altitude-linear", 60)),
        }
        l_rec = lunar_record_from_eclipse_geometry("m5-lunar-bridge", "M5 Lunar Bridge", phases, moons, prov)
        adapter.add_record(l_rec)
        l_sj = adapter.site_circumstances("m5-lunar-bridge", "st-johns", decision_cutoff_utc="2026-12-23T21:00:00Z")
        l_wb = adapter.site_circumstances("m5-lunar-bridge", "whitbourne", decision_cutoff_utc="2026-12-23T21:00:00Z")
        self.assertEqual(l_sj["status"], "not_visible")
        self.assertEqual(l_wb["status"], "visible_clipped")
        self.assertTrue(l_wb["clipped_at_moonrise"])


if __name__ == "__main__":
    unittest.main()
