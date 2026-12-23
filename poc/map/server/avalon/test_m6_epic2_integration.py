"""Combined M6.2 epic integration tests (Epic #818).

Exercises all six merged M6.2 modules together in one Avalon ``EventIndex``:
- ``event_index.py`` (#827) — multi-edition ADR 0001/0002 index & HTTP query routes
- ``planets_moon_adapter.py`` (#829) — planets, Moon phase & dark-sky windows
- ``eclipse_adapter.py`` (#830) — solar & lunar eclipse contacts by site
- ``shower_deepsky_adapter.py`` (#831) — meteor showers, deep-sky fields & custom targets
- ``transient_events_adapter.py`` (#832) — comets, occultations & illuminated passes
- ``aurora_adapter.py`` (#833) — OVATION aurora forecast-validity gating

Everything runs 100% offline with $0 spend and zero dependence on
``~/.local/state/``. Retained Horizons #18 Jupiter is read from the committed
repository directory ``docs/experiments/18-jupiter-track/``; Dec 23 DE441
Sun/Moon samples use deterministic offline envelopes matching the verified
retained values; synthetic simulation fixtures are explicitly segregated into
``evidence_kind="simulation"`` adapters and never silently substituted for
``provider`` or ``retained`` queries.
"""

from __future__ import annotations

import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from . import event_catalogue
from .aurora_adapter import (
    AuroraForecastAdapter,
    OvationEdition,
    build_replay_aurora_fixture,
    ovation_reading_from_raw,
)
from .eclipse_adapter import (
    ContactPoint,
    EclipseAdapter,
    EclipseProvenance,
    SolarEclipseRecord,
    SolarSiteCircumstances,
    build_synthetic_eclipse_adapter,
)
from .event_geometry import PUBLIC_SITES, utc
from .event_index import (
    CATEGORIES,
    CoverageSpan,
    EventIndex,
    EventQuery,
    HorizonProfile,
    HorizonSector,
    default_event_index,
)
from .planets_moon_adapter import (
    DEFAULT_JUPITER_DIR,
    EphemerisSeries,
    PlanetsMoonAdapter,
    load_retained_jupiter_series,
    parse_horizons_ephemeris,
)
from .routes import register
from .shower_deepsky_adapter import (
    CustomCoordinateTarget,
    MeteorShowerRecord,
    ShowerDeepSkyAdapter,
    build_reference_deep_sky_fields,
    moon_track_from_ephemeris_series,
)
from .transient_events_adapter import (
    FootprintCoverage,
    OccultationContact,
    OccultationRecord,
    OccultationSiteTrack,
    SatellitePassRecord,
    SatellitePassSiteTrack,
    TransientEventsAdapter,
    TransientProvenance,
    UncertaintySpec,
    build_synthetic_transient_adapter,
)


DEC23_CUTOFF = "2026-12-23T01:00:00Z"
DEC23_AS_OF = "2026-12-23T21:00:00Z"
DEC23_EXPIRED_AS_OF = "2026-12-30T00:00:00Z"
REPLAY_CUTOFF = "2026-12-23T21:00:00Z"
REPLAY_CUTOFF_LATE = "2026-12-23T21:10:00Z"
POLICY_JUPITER_EXPIRES = "2027-01-11T00:00:00Z"


def _make_horizons_envelope(
    *,
    target_line: str,
    lon_e: float,
    lat: float,
    alt_km: float,
    rows: list[tuple[str, str, str]],
    start_label: str,
    stop_label: str,
    received_utc: str,
) -> dict:
    body = "\n".join(f" {ts}, , , {az}, {alt}," for ts, az, alt in rows)
    result = (
        f"Target body name: {target_line}\n"
        f"Start time      : A.D. {start_label} UT\n"
        f"Stop  time      : A.D. {stop_label} UT\n"
        f"Step-size       : 1 hours\n"
        f"Center geodetic : {lon_e}, {lat}, {alt_km}\n"
        f"Atmos refraction: NO (AIRLESS)\n"
        f" Date__(UT)__HR:MN, , ,Azimuth_(a-app), Elevation_(a-app),\n"
        f"$$SOE\n{body}\n$$EOE\n"
    )
    return {
        "received_utc": received_utc,
        "response": {
            "signature": {"version": "1.2", "source": "NASA/JPL Horizons API"},
            "result": result,
        },
    }


def _dec23_sun_moon_series(*, expires_utc: str | None = "2026-12-29T18:11:12.862712Z") -> list[EphemerisSeries]:
    """Deterministic offline envelopes matching verified 2026-12-23 DE441 values."""
    specs = [
        (
            "st-johns", "sun", "Sun (10) {source: DE441}", 307.29, 47.56, 0.050,
            "2026-12-22T18:11:13.522452Z",
            [
                ("2026-Dec-23 00:00", "281.253908", "-42.157487"),
                ("2026-Dec-23 01:00", "295.794398", "-51.743307"),
                ("2026-Dec-23 02:00", "315.615991", "-59.977680"),
                ("2026-Dec-23 03:00", "343.603153", "-65.154052"),
            ],
        ),
        (
            "whitbourne", "sun", "Sun (10) {source: DE441}", 306.45, 47.42, 0.050,
            "2026-12-22T18:11:13.969998Z",
            [
                ("2026-Dec-23 00:00", "280.415655", "-41.626333"),
                ("2026-Dec-23 01:00", "294.711322", "-51.289683"),
                ("2026-Dec-23 02:00", "314.137338", "-59.674242"),
                ("2026-Dec-23 03:00", "341.724752", "-65.118557"),
            ],
        ),
        (
            "st-johns", "moon", "Moon (301) {source: DE441}", 307.29, 47.56, 0.050,
            "2026-12-22T18:11:14.415754Z",
            [
                ("2026-Dec-23 00:00", "113.524630", "55.251565"),
                ("2026-Dec-23 01:00", "133.272797", "63.505948"),
                ("2026-Dec-23 02:00", "162.882040", "68.815687"),
                ("2026-Dec-23 03:00", "199.064288", "68.682161"),
            ],
        ),
        (
            "whitbourne", "moon", "Moon (301) {source: DE441}", 306.45, 47.42, 0.050,
            "2026-12-22T18:11:14.868554Z",
            [
                ("2026-Dec-23 00:00", "112.393802", "54.776591"),
                ("2026-Dec-23 01:00", "131.664875", "63.176515"),
                ("2026-Dec-23 02:00", "160.731167", "68.770706"),
                ("2026-Dec-23 03:00", "197.138675", "68.996834"),
            ],
        ),
    ]
    series: list[EphemerisSeries] = []
    for site_id, target_id, target_line, lon_e, lat, alt_km, received_utc, rows in specs:
        env = _make_horizons_envelope(
            target_line=target_line,
            lon_e=lon_e,
            lat=lat,
            alt_km=alt_km,
            rows=rows,
            start_label="2026-Dec-23 00:00:00.0000",
            stop_label="2026-Dec-23 03:00:00.0000",
            received_utc=received_utc,
        )
        parsed = parse_horizons_ephemeris(
            env["response"],
            series_id=f"dec23-{target_id}-{site_id}",
            target_id=target_id,
            title=f"{target_id.title()} (DE441 offline)",
            category="moon_dark_sky",
            site_id=site_id,
            cadence_seconds=3600,
            evidence_kind="retained",
            provider_id="m6-epic2-planets-moon-retained",
            received_utc=env["received_utc"],
            expires_utc=expires_utc,
            registered_sites=PUBLIC_SITES,
        )
        series.append(parsed)
    return series


def _ursids_shower_fixture(
    *,
    received_utc: str = "2026-12-23T20:00:00Z",
    expires_utc: str | None = "2026-12-30T00:00:00Z",
) -> MeteorShowerRecord:
    """Synthetic Ursids crossing local midnight in America/St_Johns."""
    return MeteorShowerRecord(
        shower_id="ursids",
        name="Ursids (synthetic integration fixture)",
        iau_code="URS",
        # 2026-12-23 23:30 NST -> 2026-12-24 02:30 NST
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
        provider_id="m6-epic2-shower-sim",
        provider_edition="sim-v1",
        revision="r1",
        received_utc=received_utc,
        expires_utc=expires_utc,
        cadence_seconds=1800,
    )


def _custom_target_fixture(
    *,
    received_utc: str = "2026-12-23T20:00:00Z",
    expires_utc: str | None = "2026-12-30T00:00:00Z",
) -> CustomCoordinateTarget:
    return CustomCoordinateTarget(
        target_id="custom-ngc1499-sim",
        name="California Nebula (synthetic custom coords)",
        ra_deg=60.8,
        dec_deg=36.4,
        epoch="J2000",
        field_extent_arcmin=160.0,
        minor_arcmin=40.0,
        position_angle_deg=110.0,
        evidence_kind="simulation",
        provider_id="m6-epic2-shower-sim",
        received_utc=received_utc,
        expires_utc=expires_utc,
        valid_start_utc="2026-12-24T00:00:00Z",
        valid_end_utc="2026-12-24T04:00:00Z",
        cadence_seconds=3600,
    )


def _build_integrated_index(*, include_jupiter_policy_expiry: bool = True) -> tuple[EventIndex, dict[str, object]]:
    """Register all five M6.2 event-class adapters into default_event_index()."""
    jup_series = load_retained_jupiter_series(
        DEFAULT_JUPITER_DIR,
        provider_id="m6-epic2-planets-moon-retained",
        expires_utc=POLICY_JUPITER_EXPIRES if include_jupiter_policy_expiry else None,
    )
    if not jup_series:
        raise AssertionError("Expected committed #18 Jupiter series")

    dec23_series = _dec23_sun_moon_series()
    planets_moon = PlanetsMoonAdapter(
        [*jup_series, *dec23_series],
        provider_id="m6-epic2-planets-moon-retained",
        evidence_kind="retained",
    )

    moon_tracks = [moon_track_from_ephemeris_series(s) for s in dec23_series if s.target_id == "moon"]
    dso_fields = build_reference_deep_sky_fields(
        evidence_kind="retained",
        provider_id="m6-epic2-dso-retained",
        received_utc="2026-12-22T19:00:00Z",
        expires_utc="2026-12-29T18:11:12Z",
        valid_start_utc="2026-12-23T00:00:00Z",
        valid_end_utc="2026-12-23T03:00:00Z",
        cadence_seconds=3600,
    )
    dso_retained = ShowerDeepSkyAdapter(
        deep_sky_fields=dso_fields,
        moon_tracks=moon_tracks,
        provider_id="m6-epic2-dso-retained",
        evidence_kind="retained",
    )

    shower_custom_sim = ShowerDeepSkyAdapter(
        showers=(_ursids_shower_fixture(),),
        custom_targets=(_custom_target_fixture(),),
        provider_id="m6-epic2-shower-sim",
        evidence_kind="simulation",
    )

    eclipse_sim = build_synthetic_eclipse_adapter()
    transient_sim = build_synthetic_transient_adapter()
    aurora_sim = build_replay_aurora_fixture()

    extra = (planets_moon, dso_retained, shower_custom_sim, eclipse_sim, transient_sim, aurora_sim)
    index = default_event_index(extra_adapters=extra)
    handles = {
        "planets_moon": planets_moon,
        "dso_retained": dso_retained,
        "shower_custom_sim": shower_custom_sim,
        "eclipse_sim": eclipse_sim,
        "transient_sim": transient_sim,
        "aurora_sim": aurora_sim,
    }
    return index, handles


class _FaultyAdapter:
    """Adapter that raises on coverage() and editions() to test isolation."""

    provider_id = "faulty-test-adapter"
    categories = ("custom",)
    evidence_kind = "simulation"

    def coverage(self) -> list[CoverageSpan]:
        raise RuntimeError("simulated adapter coverage failure")

    def editions(self, **kwargs):
        raise RuntimeError("simulated adapter editions failure")


class M6Epic2IntegrationTests(unittest.TestCase):
    """Combined M6.2 epic verification across all 6 merged modules."""

    def test_all_five_adapters_register_and_cover_all_categories_two_sites(self):
        index, _ = _build_integrated_index()

        # Confirm all 10 EventIndex categories are covered across registered adapters
        covered_categories = {
            cat
            for adapter in index.registry.list_adapters()
            for cat in adapter["categories"]
        }
        self.assertEqual(covered_categories, set(CATEGORIES))

        # 1. Retained planets (committed #18 Jupiter) with explicit policy expiry
        jup = index.query(EventQuery(
            start_utc="2027-01-10T00:00:00Z",
            end_utc="2027-01-10T05:00:00Z",
            decision_cutoff_utc=REPLAY_CUTOFF,
            as_of_utc=DEC23_AS_OF,
            categories=("planets",),
            site_ids=("st-johns", "whitbourne"),
            evidence_kinds=("retained",),
        ))
        self.assertEqual(jup["status"], "ok")
        self.assertFalse(jup["silent_fallback_permitted"])
        jup_evt = next(e for e in jup["events"] if e["provider_id"] == "m6-epic2-planets-moon-retained")
        self.assertEqual(jup["probability_claim_status"], "none")
        self.assertEqual(jup_evt["evidence_kind"], "retained")
        for site_id in ("st-johns", "whitbourne"):
            sv = jup_evt["site_visibility"][site_id]
            self.assertEqual(sv["horizon_status"], "unknown")
            self.assertEqual(sv["visibility_status"], "unknown")
            self.assertEqual(sv["display_timezone"], "America/St_Johns")
            self.assertEqual(sv["source_dates"]["source_date"], "2026-12-21")
            self.assertEqual(sv["source_dates"]["expires_utc"], POLICY_JUPITER_EXPIRES)
            self.assertGreaterEqual(len(sv["bearings"]), 11)
            self.assertEqual(sv["bearings"][0]["local"]["zone"], "NST")
            self.assertIn(sv["bearings"][0]["compass"], ("N", "NE", "E", "SE", "S", "SW", "W", "NW"))

        # 2. Retained moon_dark_sky (Dec 23 DE441 Sun/Moon)
        dm = index.query(EventQuery(
            start_utc="2026-12-23T00:00:00Z",
            end_utc="2026-12-23T03:00:00Z",
            decision_cutoff_utc=DEC23_CUTOFF,
            as_of_utc=DEC23_AS_OF,
            categories=("moon_dark_sky",),
            site_ids=("st-johns", "whitbourne"),
            evidence_kinds=("retained",),
        ))
        self.assertEqual(dm["status"], "ok")
        dm_ids = {e["event_id"] for e in dm["events"] if e["provider_id"] == "m6-epic2-planets-moon-retained"}
        self.assertEqual(
            dm_ids,
            {
                "m6-epic2-planets-moon-retained:sun:2026-12-23",
                "m6-epic2-planets-moon-retained:moon:2026-12-23",
                "m6-epic2-planets-moon-retained:dark-sky:2026-12-23",
            },
        )
        moon_evt = next(e for e in dm["events"] if e["event_id"].endswith(":moon:2026-12-23"))
        sj_transit = moon_evt["metadata"]["site_analysis"]["st-johns"]["rise_transit_set"]["transits"][0]
        wb_transit = moon_evt["metadata"]["site_analysis"]["whitbourne"]["rise_transit_set"]["transits"][0]
        self.assertLess(sj_transit["valid_utc"], wb_transit["valid_utc"])  # St. John's is east of Whitbourne

        # 3. Retained deep_sky with cross-adapter Moon separation from planets_moon_adapter
        dso = index.query(EventQuery(
            start_utc="2026-12-23T00:00:00Z",
            end_utc="2026-12-23T03:00:00Z",
            decision_cutoff_utc=DEC23_CUTOFF,
            as_of_utc=DEC23_AS_OF,
            categories=("deep_sky",),
            site_ids=("st-johns", "whitbourne"),
            evidence_kinds=("retained",),
        ))
        self.assertEqual(dso["status"], "ok")
        self.assertEqual({e["target_id"] for e in dso["events"]}, {"m31", "m42", "m45", "ngc-7000"})
        m31 = next(e for e in dso["events"] if e["target_id"] == "m31")
        for site_id in ("st-johns", "whitbourne"):
            sep = m31["metadata"]["moon_separation"][site_id]
            self.assertEqual(sep["status"], "available")
            self.assertAlmostEqual(sep["min_separation_deg"], 53.7, delta=0.1)

        # 4. Simulation shower + custom + transient + aurora across their covered window (21Z..06Z)
        all_sim = index.query(EventQuery(
            start_utc="2026-12-23T21:00:00Z",
            end_utc="2026-12-24T06:00:00Z",
            decision_cutoff_utc=REPLAY_CUTOFF,
            as_of_utc=DEC23_AS_OF,
            categories=("meteor_shower", "custom", "comet", "occultation", "satellite_pass", "aurora"),
            site_ids=("st-johns", "whitbourne"),
            evidence_kinds=("simulation",),
        ))
        self.assertEqual(all_sim["status"], "ok")
        self.assertFalse(all_sim["silent_fallback_permitted"])
        seen_cats = {e["category"] for e in all_sim["events"]}
        self.assertEqual(seen_cats, {"meteor_shower", "custom", "comet", "occultation", "satellite_pass", "aurora"})
        for event in all_sim["events"]:
            self.assertEqual(event["evidence_kind"], "simulation")
            self.assertEqual(event["source_date"], "2026-12-23")
            self.assertIn("st-johns", event["site_visibility"])
            self.assertIn("whitbourne", event["site_visibility"])
            for site_id in ("st-johns", "whitbourne"):
                sv = event["site_visibility"][site_id]
                self.assertEqual(sv["display_timezone"], "America/St_Johns")
                self.assertEqual(sv["source_dates"]["source_date"], "2026-12-23")
                if sv["bearings"]:
                    self.assertEqual(sv["bearings"][0]["local"]["zone"], "NST")
                    self.assertIn(sv["bearings"][0]["compass"], ("N", "NE", "E", "SE", "S", "SW", "W", "NW"))

        # Extending past 06:00Z honestly reports coverage_partial with the exact uncovered gap
        sim_gap = index.query(EventQuery(
            start_utc="2026-12-23T21:00:00Z",
            end_utc="2026-12-24T07:00:00Z",
            decision_cutoff_utc=REPLAY_CUTOFF,
            as_of_utc=DEC23_AS_OF,
            categories=("meteor_shower", "custom", "comet", "occultation", "satellite_pass", "aurora"),
            site_ids=("st-johns", "whitbourne"),
            evidence_kinds=("simulation",),
        ))
        self.assertEqual(sim_gap["status"], "coverage_partial")
        self.assertEqual(
            sim_gap["coverage"]["uncovered_gaps"],
            [{"start_utc": "2026-12-24T06:00:00Z", "end_utc": "2026-12-24T07:00:00Z"}],
        )

    def test_single_site_horizon_never_borrowed_by_other_site(self):
        index, _ = _build_integrated_index()
        # Register a real horizon profile for st-johns ONLY
        index.register_horizon(HorizonProfile(
            site_id="st-johns",
            sectors=(HorizonSector(0.0, 360.0, 10.0, source="synthetic-dem"),),
            source="synthetic-dem",
            edition="v1",
        ))
        res = index.query(EventQuery(
            start_utc="2027-01-10T01:00:00Z",
            end_utc="2027-01-10T05:00:00Z",
            decision_cutoff_utc=REPLAY_CUTOFF,
            as_of_utc=DEC23_AS_OF,
            categories=("planets",),
            site_ids=("st-johns", "whitbourne"),
            evidence_kinds=("retained",),
        ))
        self.assertEqual(res["status"], "ok")
        jup = next(e for e in res["events"] if e["provider_id"] == "m6-epic2-planets-moon-retained")
        sj = jup["site_visibility"]["st-johns"]
        wb = jup["site_visibility"]["whitbourne"]
        self.assertEqual(sj["horizon_status"], "available")
        self.assertIn(sj["visibility_status"], ("visible", "partial"))
        self.assertGreaterEqual(len(sj["visibility_intervals"]), 1)
        self.assertIn("start_local", sj["visibility_intervals"][0])
        self.assertEqual(sj["visibility_intervals"][0]["start_local"]["zone"], "NST")
        self.assertTrue(sj["visibility_intervals"][0]["crosses_local_midnight"])
        self.assertIn("end_utc", sj["visibility_intervals"][0])
        self.assertIn("compass_start", sj["visibility_intervals"][0])
        self.assertEqual(sj["source_dates"]["horizon_source"], "synthetic-dem")
        # Whitbourne has no horizon profile and MUST stay strictly unknown
        self.assertEqual(wb["horizon_status"], "unknown")
        self.assertEqual(wb["visibility_status"], "unknown")
        self.assertEqual(wb["visibility_intervals"], [])
        self.assertIsNone(wb["source_dates"]["horizon_source"])

    def test_eclipse_partial_site_no_totality_and_lunar_moonset_clipping(self):
        index, handles = _build_integrated_index()
        eclipse_adapter: EclipseAdapter = handles["eclipse_sim"]  # type: ignore[assignment]

        # Solar eclipse: distant total event; Avalon anchors see partial ONLY
        solar_q = index.query(EventQuery(
            start_utc="2026-08-12T16:00:00Z",
            end_utc="2026-08-12T19:00:00Z",
            decision_cutoff_utc="2026-08-01T00:00:00Z",
            as_of_utc="2026-08-01T00:00:00Z",
            categories=("eclipse",),
            site_ids=("st-johns", "whitbourne"),
            evidence_kinds=("simulation",),
        ))
        self.assertEqual(solar_q["status"], "ok")
        solar_evt = solar_q["events"][0]
        self.assertEqual(solar_evt["event_id"], "synthetic-solar-2026-08-12")
        self.assertEqual(solar_evt["source_date"], "2026-07-01")
        self.assertEqual(solar_evt["site_visibility"]["st-johns"]["bearings"][0]["local"]["zone"], "NDT")
        self.assertEqual(solar_evt["site_visibility"]["whitbourne"]["bearings"][0]["local"]["zone"], "NDT")

        totality_site = eclipse_adapter.site_circumstances(
            "synthetic-solar-2026-08-12",
            "synthetic-totality-site",
            decision_cutoff_utc="2026-08-01T00:00:00Z",
            as_of_utc="2026-08-01T00:00:00Z",
        )
        self.assertTrue(totality_site["has_totality"])
        self.assertIn("C2", totality_site["contacts"])
        self.assertIn("C3", totality_site["contacts"])

        for site_id in ("st-johns", "whitbourne"):
            circ = eclipse_adapter.site_circumstances(
                "synthetic-solar-2026-08-12",
                site_id,
                decision_cutoff_utc="2026-08-01T00:00:00Z",
                as_of_utc="2026-08-01T00:00:00Z",
            )
            self.assertEqual(circ["phase"], "partial")
            self.assertFalse(circ["has_totality"])
            self.assertIsNone(circ["contacts"].get("C2"))
            self.assertIsNone(circ["contacts"].get("C3"))
            self.assertFalse(circ["safety_notice"]["naked_eye_safe_during_event"])
            self.assertEqual(circ["safety_notice"]["iso_filter_standard"], "ISO 12312-2")
            self.assertEqual(circ["probability_claim_status"], "none")

        # Lunar eclipse: clipped at site-specific moonset, post-moonset contacts retained verbatim
        lunar_q = index.query(EventQuery(
            start_utc="2027-02-20T07:00:00Z",
            end_utc="2027-02-20T14:00:00Z",
            decision_cutoff_utc=REPLAY_CUTOFF,
            as_of_utc=DEC23_AS_OF,
            categories=("eclipse",),
            site_ids=("st-johns", "whitbourne"),
            evidence_kinds=("simulation",),
        ))
        self.assertEqual(lunar_q["status"], "ok")
        lunar_evt = lunar_q["events"][0]
        self.assertEqual(lunar_evt["event_id"], "synthetic-lunar-2027-02-20")
        self.assertEqual(lunar_evt["source_date"], "2026-07-01")
        self.assertEqual(lunar_evt["site_visibility"]["st-johns"]["bearings"][0]["local"]["zone"], "NST")
        self.assertEqual(lunar_evt["site_visibility"]["whitbourne"]["bearings"][0]["local"]["zone"], "NST")

        for site_id, expected_moonset in (
            ("st-johns", "2027-02-20T11:00:00Z"),
            ("whitbourne", "2027-02-20T11:03:45Z"),
        ):
            circ = eclipse_adapter.site_circumstances(
                "synthetic-lunar-2027-02-20",
                site_id,
                decision_cutoff_utc=REPLAY_CUTOFF,
                as_of_utc=DEC23_AS_OF,
            )
            self.assertEqual(circ["status"], "visible_clipped")
            self.assertTrue(circ["clipped_at_moonset"])
            self.assertEqual(circ["moonset_utc"], expected_moonset)
            self.assertEqual(circ["visible_intervals"][-1]["end_utc"], expected_moonset)
            u3 = circ["contacts"]["U3"]
            self.assertFalse(u3["visible"])
            self.assertEqual(u3["visibility_reason"], "after_moonset")
            self.assertEqual(u3["utc"], "2027-02-20T11:34:54.50Z")
            self.assertEqual(u3["precision_seconds"], 0.01)

    def test_shower_crossing_midnight_keeps_one_event_id_and_zhr_honesty(self):
        index, _ = _build_integrated_index()
        slices = (
            ("2026-12-24T03:00:00Z", "2026-12-24T06:00:00Z"),  # full window
            ("2026-12-24T03:00:00Z", "2026-12-24T03:29:00Z"),  # 2026-12-23 NST (pre-midnight)
            ("2026-12-24T03:30:00Z", "2026-12-24T06:00:00Z"),  # 2026-12-24 NST (post-midnight)
        )
        seen_ids = set()
        for start_utc, end_utc in slices:
            res = index.query(EventQuery(
                start_utc=start_utc,
                end_utc=end_utc,
                decision_cutoff_utc=REPLAY_CUTOFF,
                as_of_utc=DEC23_AS_OF,
                categories=("meteor_shower",),
                site_ids=("st-johns", "whitbourne"),
                evidence_kinds=("simulation",),
            ))
            self.assertEqual(res["status"], "ok")
            evts = [e for e in res["events"] if e["provider_id"] == "m6-epic2-shower-sim"]
            self.assertEqual(len(evts), 1)
            evt = evts[0]
            seen_ids.add(evt["event_id"])
            self.assertTrue(evt["crosses_local_midnight"])
            zhr = evt["metadata"]["zhr"]
            self.assertFalse(zhr["zhr_is_guaranteed_rate"])
            self.assertEqual(zhr["observed_rate_status"], "uncalibrated_reference_only")
            self.assertEqual(evt["metadata"]["probability_claim_status"], "none")
            self.assertEqual(res["probability_claim_status"], "none")
        self.assertEqual(seen_ids, {"m6-epic2-shower-sim:meteor_shower:ursids:2026-12-24"})

        # Expired Moon track fed into DSO adapter marks Moon separation strictly unknown
        expired_moon = [moon_track_from_ephemeris_series(s) for s in _dec23_sun_moon_series(expires_utc="2026-12-22T20:00:00Z") if s.target_id == "moon"]
        dso_fields = build_reference_deep_sky_fields(
            evidence_kind="retained",
            provider_id="m6-epic2-dso-exp-moon",
            received_utc="2026-12-22T19:00:00Z",
            expires_utc="2026-12-29T18:11:12Z",
            valid_start_utc="2026-12-23T00:00:00Z",
            valid_end_utc="2026-12-23T03:00:00Z",
            cadence_seconds=3600,
        )
        exp_idx = EventIndex()
        exp_idx.register_adapter(ShowerDeepSkyAdapter(
            deep_sky_fields=dso_fields,
            moon_tracks=expired_moon,
            provider_id="m6-epic2-dso-exp-moon",
            evidence_kind="retained",
        ))
        res_exp_moon = exp_idx.query(EventQuery(
            start_utc="2026-12-23T00:00:00Z",
            end_utc="2026-12-23T03:00:00Z",
            decision_cutoff_utc=DEC23_CUTOFF,
            as_of_utc=DEC23_AS_OF,
            categories=("deep_sky",),
            site_ids=("st-johns", "whitbourne"),
            evidence_kinds=("retained",),
        ))
        self.assertEqual(res_exp_moon["status"], "ok")
        for evt in res_exp_moon["events"]:
            for site_id in ("st-johns", "whitbourne"):
                sep = evt["metadata"]["moon_separation"][site_id]
                self.assertEqual(sep["status"], "unknown")
                self.assertIsNone(sep["min_separation_deg"])

    def test_occultation_and_pass_missing_whitbourne_inherit_no_contacts(self):
        index, _ = _build_integrated_index()

        # Querying both sites returns st-johns resolved, whitbourne strictly unknown
        both = index.query(EventQuery(
            start_utc="2026-12-24T00:00:00Z",
            end_utc="2026-12-24T06:00:00Z",
            decision_cutoff_utc=REPLAY_CUTOFF,
            as_of_utc=DEC23_AS_OF,
            categories=("occultation", "satellite_pass"),
            site_ids=("st-johns", "whitbourne"),
            evidence_kinds=("simulation",),
        ))
        self.assertEqual(both["status"], "ok")
        by_id = {e["event_id"]: e for e in both["events"]}

        occ = by_id["synthetic-occult-star-2026-12-24"]
        occ_sj = occ["metadata"]["sites"]["st-johns"]
        occ_wb = occ["metadata"]["sites"]["whitbourne"]
        self.assertEqual(occ_sj["status"], "resolved")
        self.assertIn("D", occ_sj["contacts"])
        self.assertIn("R", occ_sj["contacts"])
        self.assertEqual(occ_wb["status"], "unknown")
        self.assertEqual(occ_wb["contacts"], {})
        self.assertIn("missing_site_track", occ_wb["missing_reasons"])
        self.assertEqual(occ["site_visibility"]["whitbourne"]["visibility_status"], "unknown")

        sat = by_id["synthetic-pass-100123-2026-12-24"]
        sat_sj = sat["metadata"]["sites"]["st-johns"]
        sat_wb = sat["metadata"]["sites"]["whitbourne"]
        self.assertEqual(sat_sj["status"], "resolved")
        self.assertTrue(sat["crosses_local_midnight"])
        self.assertGreaterEqual(len(sat_sj["illumination_intervals"]), 1)
        self.assertEqual(sat_sj["illumination_intervals"][0]["clipped_end_by"], "shadow_entry")
        self.assertEqual(sat_wb["status"], "unknown")
        self.assertEqual(sat_wb["illumination_intervals"], [])
        self.assertIsNone(sat_wb["shadow_entry_utc"])
        self.assertIn("missing_site_track", sat_wb["missing_reasons"])

        # Querying whitbourne alone returns empty_search (zero inherited events)
        wb_only = index.query(EventQuery(
            start_utc="2026-12-24T00:00:00Z",
            end_utc="2026-12-24T06:00:00Z",
            decision_cutoff_utc=REPLAY_CUTOFF,
            as_of_utc=DEC23_AS_OF,
            categories=("occultation", "satellite_pass"),
            site_ids=("whitbourne",),
            evidence_kinds=("simulation",),
        ))
        self.assertEqual(wb_only["status"], "empty_search")
        self.assertEqual(wb_only["events"], [])

    def test_aurora_2200_target_cannot_support_2310_setup_and_zero_vs_missing(self):
        index, _ = _build_integrated_index()

        # At 21:00Z cutoff, 23:15Z edition (rec 21:05Z) is excluded; only 22:00Z is eligible
        at_2100 = index.query(EventQuery(
            start_utc="2026-12-23T21:00:00Z",
            end_utc="2026-12-24T01:00:00Z",
            decision_cutoff_utc=REPLAY_CUTOFF,
            as_of_utc=DEC23_AS_OF,
            categories=("aurora",),
            site_ids=("st-johns", "whitbourne"),
            evidence_kinds=("simulation",),
        ))
        self.assertEqual(at_2100["status"], "ok")
        evt = at_2100["events"][0]
        meta = evt["metadata"]
        self.assertFalse(meta["supports_setup"])
        self.assertEqual(meta["forecast_support_status"], "unsupported_beyond_forecast_target")
        self.assertEqual(meta["next_update_utc"], "2026-12-23T21:05:00Z")
        self.assertEqual(meta["next_update_local"]["iso"], "2026-12-23T17:35:00-03:30")
        self.assertEqual(meta["probability_claim_status"], "uncalibrated-withheld")
        # Native zero strictly distinct from missing
        sj_plan = meta["site_plans"]["st-johns"]
        wb_plan = meta["site_plans"]["whitbourne"]
        self.assertEqual(sj_plan["ovation_probability_pct"], 0)
        self.assertEqual(sj_plan["value_status"], "native_zero")
        self.assertTrue(sj_plan["available"])
        self.assertIsNone(wb_plan["ovation_probability_pct"])
        self.assertEqual(wb_plan["value_status"], "missing")
        self.assertFalse(wb_plan["available"])
        excluded = at_2100["deduplication"]["excluded_editions"]
        self.assertTrue(any(e["reason"] == "receipt_after_cutoff" for e in excluded))

        # At 21:10Z reassessment, 23:15Z edition arrives and flips support to True
        at_2110 = index.query(EventQuery(
            start_utc="2026-12-23T21:00:00Z",
            end_utc="2026-12-24T01:00:00Z",
            decision_cutoff_utc=REPLAY_CUTOFF_LATE,
            as_of_utc=REPLAY_CUTOFF_LATE,
            categories=("aurora",),
            site_ids=("st-johns", "whitbourne"),
            evidence_kinds=("simulation",),
        ))
        self.assertEqual(at_2110["status"], "ok")
        meta_late = at_2110["events"][0]["metadata"]
        self.assertTrue(meta_late["supports_setup"])
        self.assertEqual(meta_late["forecast_support_status"], "supported_future_target")
        self.assertEqual(meta_late["site_plans"]["st-johns"]["ovation_probability_pct"], 35)
        self.assertEqual(meta_late["site_plans"]["st-johns"]["value_status"], "positive")
        self.assertEqual(meta_late["site_plans"]["whitbourne"]["ovation_probability_pct"], 0)
        self.assertEqual(meta_late["site_plans"]["whitbourne"]["value_status"], "native_zero")

    def test_expired_sources_suppress_predictions_across_all_five_adapters(self):
        # 1. Retained #18 Jupiter without policy expiry -> honestly stale (missing_expires)
        no_policy_idx, _ = _build_integrated_index(include_jupiter_policy_expiry=False)
        jup_stale = no_policy_idx.query(EventQuery(
            start_utc="2027-01-10T00:00:00Z",
            end_utc="2027-01-10T05:00:00Z",
            decision_cutoff_utc=REPLAY_CUTOFF,
            as_of_utc=DEC23_AS_OF,
            categories=("planets",),
            site_ids=("st-johns", "whitbourne"),
            evidence_kinds=("retained",),
        ))
        self.assertEqual(jup_stale["status"], "stale")
        self.assertEqual(jup_stale["events"], [])
        self.assertIn("missing_expires", jup_stale["unavailable_events"][0]["eligibility"]["reasons"])

        # 2. Retained Dec 23 Sun/Moon + DSO after expiry -> expired
        exp_idx, _ = _build_integrated_index(include_jupiter_policy_expiry=True)
        dm_exp = exp_idx.query(EventQuery(
            start_utc="2026-12-23T00:00:00Z",
            end_utc="2026-12-23T03:00:00Z",
            decision_cutoff_utc=DEC23_CUTOFF,
            as_of_utc=DEC23_EXPIRED_AS_OF,
            categories=("moon_dark_sky", "deep_sky"),
            site_ids=("st-johns", "whitbourne"),
            evidence_kinds=("retained",),
        ))
        self.assertEqual(dm_exp["status"], "expired")
        self.assertEqual(dm_exp["events"], [])
        self.assertGreaterEqual(len(dm_exp["unavailable_events"]), 3)

        # 3. Expired eclipse (newer expired revision must NEVER fall back to older valid revision)
        ec_exp = EclipseAdapter(provider_id="exp-eclipse-sim", evidence_kind="simulation")
        ec_exp.add_record(SolarEclipseRecord(
            event_id="exp-solar-test",
            title="Valid older solar edition",
            global_phase="total",
            valid_start_utc="2026-12-24T17:00:00Z",
            valid_end_utc="2026-12-24T18:00:00Z",
            provenance=EclipseProvenance(
                provider_id="exp-eclipse-sim",
                provider_edition="ed-1",
                revision="r1",
                revision_seq=1,
                evidence_kind="simulation",
                received_utc="2026-12-23T19:00:00Z",
                expires_utc="2026-12-30T00:00:00Z",
            ),
            site_circumstances={
                "st-johns": SolarSiteCircumstances(
                    event_id="exp-solar-test",
                    site_id="st-johns",
                    phase="partial",
                    contacts={"MAX": ContactPoint("MAX", "2026-12-24T17:30:00Z", precision_seconds=1.0)},
                )
            },
        ))
        ec_exp.add_record(SolarEclipseRecord(
            event_id="exp-solar-test",
            title="Newer expired solar edition",
            global_phase="total",
            valid_start_utc="2026-12-24T17:00:00Z",
            valid_end_utc="2026-12-24T18:00:00Z",
            provenance=EclipseProvenance(
                provider_id="exp-eclipse-sim",
                provider_edition="ed-2",
                revision="r2",
                revision_seq=2,
                evidence_kind="simulation",
                received_utc="2026-12-23T20:00:00Z",
                expires_utc="2026-12-23T20:30:00Z",
            ),
            site_circumstances={
                "st-johns": SolarSiteCircumstances(
                    event_id="exp-solar-test",
                    site_id="st-johns",
                    phase="partial",
                    contacts={"MAX": ContactPoint("MAX", "2026-12-24T17:30:00Z", precision_seconds=1.0)},
                )
            },
        ))

        # 4. Expired shower & custom
        sh_exp = ShowerDeepSkyAdapter(
            showers=(_ursids_shower_fixture(expires_utc="2026-12-23T20:30:00Z"),),
            custom_targets=(_custom_target_fixture(expires_utc="2026-12-23T20:30:00Z"),),
            provider_id="exp-shower-sim",
            evidence_kind="simulation",
        )

        # 5. Expired orbital satellite pass (>24h old epoch even with future snapshot expiry) & occultation
        tr_exp = TransientEventsAdapter(provider_id="exp-transient-sim", evidence_kind="simulation")
        tr_exp.add_record(SatellitePassRecord(
            event_id="exp-pass-100999",
            object_name="SAT-EXPIRED-OMM",
            norad_cat_id=100999,
            title="Expired OMM satellite pass",
            valid_start_utc="2026-12-24T03:00:00Z",
            valid_end_utc="2026-12-24T03:10:00Z",
            provenance=TransientProvenance(
                provider_id="exp-transient-sim",
                provider_edition="omm-old",
                revision="r1",
                evidence_kind="simulation",
                orbital_epoch_utc="2026-12-22T12:00:00Z",  # 33 h old at 2026-12-23T21:00Z
                received_utc="2026-12-23T19:00:00Z",
                expires_utc="2026-12-30T00:00:00Z",  # snapshot unexpired, orbital epoch expired!
            ),
            footprint=FootprintCoverage(kind="point_list", covered_site_ids=("st-johns",)),
            uncertainty=UncertaintySpec(basis="test"),
            site_tracks={"st-johns": SatellitePassSiteTrack(site_id="st-johns")},
        ))
        tr_exp.add_record(OccultationRecord(
            event_id="exp-occult-old",
            target_body="(99999) Test",
            target_star="Gaia DR3 0000",
            title="Expired occultation astrometry",
            valid_start_utc="2026-12-24T01:00:00Z",
            valid_end_utc="2026-12-24T01:05:00Z",
            provenance=TransientProvenance(
                provider_id="exp-transient-sim",
                provider_edition="occ-old",
                revision="r1",
                evidence_kind="simulation",
                orbital_epoch_utc="2026-12-01T00:00:00Z",  # > 14 days old
                received_utc="2026-12-23T19:00:00Z",
                expires_utc="2026-12-30T00:00:00Z",
            ),
            footprint=FootprintCoverage(kind="point_list", covered_site_ids=("st-johns",)),
            uncertainty=UncertaintySpec(basis="test"),
            site_tracks={
                "st-johns": OccultationSiteTrack(
                    site_id="st-johns",
                    in_path=True,
                    contacts={"D": OccultationContact("D", "2026-12-24T01:02:00.123Z", precision_seconds=0.001)},
                )
            },
        ))

        # 6. Expired aurora (newer expired edition must NOT fall back to older valid edition)
        au_exp = AuroraForecastAdapter(
            editions=(
                OvationEdition(
                    edition_id="au-r1-valid",
                    event_id="exp-aurora-test",
                    observation_utc="2026-12-23T19:50:00Z",
                    forecast_target_utc="2026-12-23T22:00:00Z",
                    provider_id="exp-aurora-sim",
                    revision="r1",
                    revision_seq=1,
                    release_utc="2026-12-23T19:55:00Z",
                    received_utc="2026-12-23T19:56:00Z",
                    expires_utc="2026-12-30T00:00:00Z",
                    driver_mode="solar_wind",
                    quality="good",
                    evidence_kind="simulation",
                    site_readings={"st-johns": ovation_reading_from_raw("st-johns", 20)},
                ),
                OvationEdition(
                    edition_id="au-r2-expired",
                    event_id="exp-aurora-test",
                    observation_utc="2026-12-23T20:50:00Z",
                    forecast_target_utc="2026-12-23T22:00:00Z",
                    provider_id="exp-aurora-sim",
                    revision="r2",
                    revision_seq=2,
                    release_utc="2026-12-23T20:55:00Z",
                    received_utc="2026-12-23T20:56:00Z",
                    expires_utc="2026-12-23T20:59:00Z",
                    driver_mode="solar_wind",
                    quality="good",
                    evidence_kind="simulation",
                    site_readings={"st-johns": ovation_reading_from_raw("st-johns", 40)},
                ),
            ),
            provider_id="exp-aurora-sim",
            evidence_kind="simulation",
            arrival_plus_setup_utc="2026-12-23T23:10:00Z",
        )

        # Register expired adapters in a clean index and verify ZERO stale recommendations survive
        clean_expired = EventIndex()
        for adapter in (ec_exp, sh_exp, tr_exp, au_exp):
            clean_expired.register_adapter(adapter)

        all_expired = clean_expired.query(EventQuery(
            start_utc="2026-12-23T21:00:00Z",
            end_utc="2026-12-24T19:00:00Z",
            decision_cutoff_utc=REPLAY_CUTOFF,
            as_of_utc=DEC23_AS_OF,
            categories=("eclipse", "meteor_shower", "custom", "occultation", "satellite_pass", "aurora"),
            site_ids=("st-johns", "whitbourne"),
            evidence_kinds=("simulation",),
        ))
        self.assertEqual(all_expired["status"], "expired")
        self.assertEqual(all_expired["events"], [])
        self.assertFalse(all_expired["silent_fallback_permitted"])
        unavail_by_id = {u["event_id"]: u for u in all_expired["unavailable_events"]}
        self.assertIn("exp-solar-test", unavail_by_id)
        self.assertEqual(unavail_by_id["exp-solar-test"]["revision"], "r2")
        self.assertIn("exp-aurora-test", unavail_by_id)
        self.assertEqual(unavail_by_id["exp-aurora-test"]["revision"], "r2")
        self.assertTrue(unavail_by_id["exp-pass-100999"]["metadata"]["predictions_suppressed"])
        self.assertEqual(unavail_by_id["exp-pass-100999"]["metadata"]["predicted_count"], 0)
        self.assertTrue(unavail_by_id["exp-occult-old"]["metadata"]["predictions_suppressed"])

        # Asking for provider evidence when only retained/simulation exist -> coverage_missing
        prov_only = exp_idx.query(EventQuery(
            start_utc="2026-12-23T00:00:00Z",
            end_utc="2027-02-21T00:00:00Z",
            decision_cutoff_utc=REPLAY_CUTOFF,
            as_of_utc=DEC23_AS_OF,
            categories=CATEGORIES,
            site_ids=("st-johns", "whitbourne"),
            evidence_kinds=("provider",),
        ))
        self.assertEqual(prov_only["status"], "coverage_missing")
        self.assertEqual(prov_only["events"], [])
        self.assertFalse(prov_only["silent_fallback_permitted"])

    def test_faulty_adapter_isolation_m5_comparison_and_http_routes(self):
        index, _ = _build_integrated_index()
        index.register_adapter(_FaultyAdapter())

        # Healthy adapters continue serving despite faulty sibling adapter
        res = index.query(EventQuery(
            start_utc="2026-12-23T21:00:00Z",
            end_utc="2026-12-24T07:00:00Z",
            decision_cutoff_utc=REPLAY_CUTOFF,
            as_of_utc=DEC23_AS_OF,
            categories=("meteor_shower", "custom", "aurora"),
            site_ids=("st-johns", "whitbourne"),
            evidence_kinds=("simulation",),
        ))
        self.assertEqual(res["status"], "coverage_partial")
        self.assertGreaterEqual(len(res["events"]), 3)
        self.assertTrue(
            any(err["provider_id"] == "faulty-test-adapter" for err in res["coverage"]["adapter_errors"])
        )

        # Direct comparison against pinned M5 event_catalogue.py baseline:
        # M5 returns "ready" for retained Jupiter despite missing expires_utc,
        # whereas M6.2 returns "stale" (missing_expires) until policy expiry is asserted.
        m5_jup = event_catalogue.event_record(
            "st-johns", "jupiter", "retained", "2027-01-10T01:30:00Z", REPLAY_CUTOFF, now=utc(DEC23_AS_OF)
        )
        m5_aurora = event_catalogue.event_record(
            "st-johns", "aurora", "simulation", "2027-01-10T22:00:00Z", "2027-01-10T21:00:00Z",
            setup="2027-01-10T23:10:00Z", now=utc(DEC23_AS_OF),
        )
        m5_occult = event_catalogue.event_record(
            "st-johns", "occultation", "simulation", "2027-01-10T01:00:00Z", REPLAY_CUTOFF, now=utc(DEC23_AS_OF)
        )
        self.assertEqual(m5_jup["status"], "ready")
        self.assertEqual(m5_aurora["status"], "expired-before-setup")
        self.assertEqual(m5_occult["status"], "unresolved")

        # HTTP route parity with all 5 adapters mounted on FastAPI app.state.event_index
        app = FastAPI()
        register(app)
        app.state.event_index = index
        client = TestClient(app)

        r_get = client.get("/avalon/events/query", params={
            "start_utc": "2026-12-23T21:00:00Z",
            "end_utc": "2026-12-24T07:00:00Z",
            "decision_cutoff_utc": REPLAY_CUTOFF,
            "as_of_utc": DEC23_AS_OF,
            "category": "aurora,meteor_shower,occultation,satellite_pass",
            "site_ids": "st-johns,whitbourne",
            "evidence_kinds": "simulation",
        })
        self.assertEqual(r_get.status_code, 200, r_get.text)
        self.assertEqual(r_get.headers["cache-control"], "no-store")
        body = r_get.json()
        self.assertIn(body["status"], ("ok", "coverage_partial"))
        self.assertEqual(
            {e["category"] for e in body["events"]},
            {"aurora", "meteor_shower", "occultation", "satellite_pass"},
        )

        # POST rejects private coordinate keys and naive timestamps
        r_priv = client.post("/avalon/events/query", json={
            "start_utc": "2026-12-23T21:00:00Z",
            "end_utc": "2026-12-24T07:00:00Z",
            "decision_cutoff_utc": REPLAY_CUTOFF,
            "latitude": 47.56,
        })
        self.assertEqual(r_priv.status_code, 400)
        self.assertNotIn("47.56", r_priv.text)

        r_naive = client.post("/avalon/events/query", json={
            "start_utc": "2026-12-23T21:00:00",
            "end_utc": "2026-12-24T07:00:00Z",
            "decision_cutoff_utc": REPLAY_CUTOFF,
        })
        self.assertEqual(r_naive.status_code, 400)


if __name__ == "__main__":
    unittest.main()
