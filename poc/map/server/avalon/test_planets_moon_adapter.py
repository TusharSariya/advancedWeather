"""Regression tests for Planets, Moon phases & dark-sky adapter (M6.2.2 / #829)."""

from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from .event_geometry import PUBLIC_SITES
from .event_index import (
    EventAdapter,
    EventIndex,
    EventIndexError,
    EventQuery,
    HorizonProfile,
    HorizonSector,
    SkyPoint,
    default_event_index,
)
from .planets_moon_adapter import (
    DEFAULT_JUPITER_DIR,
    EphemerisSeries,
    PlanetsMoonAdapter,
    build_retained_planets_moon_adapter,
    compute_dark_sky_windows,
    compute_moon_phase_and_moonlight,
    compute_rise_transit_set,
    compute_twilight_windows,
    gap_safe_site_visibility,
    load_retained_jupiter_series,
    load_retained_sun_moon_series,
    parse_horizons_ephemeris,
    register_planets_moon_adapter,
    segment_ephemeris_track,
)


def _utc_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _make_horizons_envelope(
    *,
    target_line: str,
    lon_e: float,
    lat: float,
    alt_km: float,
    rows: list[tuple[str, str, str]],
    start_label: str,
    stop_label: str,
    step_label: str = "1 hours",
    version: str = "1.2",
    received_utc: str = "2026-12-22T18:11:13.522452Z",
) -> dict:
    body = "\n".join(f" {ts}, , , {az}, {alt}," for ts, az, alt in rows)
    result = (
        f"Target body name: {target_line}\n"
        f"Start time      : A.D. {start_label} UT\n"
        f"Stop  time      : A.D. {stop_label} UT\n"
        f"Step-size       : {step_label}\n"
        f"Center geodetic : {lon_e}, {lat}, {alt_km}\n"
        f"Atmos refraction: NO (AIRLESS)\n"
        f" Date__(UT)__HR:MN, , ,Azimuth_(a-app), Elevation_(a-app),\n"
        f"$$SOE\n{body}\n$$EOE\n"
    )
    return {
        "received_utc": received_utc,
        "response": {
            "signature": {"version": version, "source": "NASA/JPL Horizons API"},
            "result": result,
        },
    }


def _dec23_sun_moon_series() -> list[EphemerisSeries]:
    """Deterministic offline envelopes using the verified 2026-12-23 DE441 values."""
    exp = "2026-12-29T18:11:12.862712Z"
    specs = [
        ("st-johns", "sun", "Sun (10) {source: DE441}", 307.29, 47.56, 0.050, "2026-12-22T18:11:13.522452Z", [
            ("2026-Dec-23 00:00", "281.253908", "-42.157487"),
            ("2026-Dec-23 01:00", "295.794398", "-51.743307"),
            ("2026-Dec-23 02:00", "315.615991", "-59.977680"),
            ("2026-Dec-23 03:00", "343.603153", "-65.154052"),
        ]),
        ("whitbourne", "sun", "Sun (10) {source: DE441}", 306.45, 47.42, 0.050, "2026-12-22T18:11:13.969998Z", [
            ("2026-Dec-23 00:00", "280.415655", "-41.626333"),
            ("2026-Dec-23 01:00", "294.711322", "-51.289683"),
            ("2026-Dec-23 02:00", "314.137338", "-59.674242"),
            ("2026-Dec-23 03:00", "341.724752", "-65.118557"),
        ]),
        ("st-johns", "moon", "Moon (301) {source: DE441}", 307.29, 47.56, 0.050, "2026-12-22T18:11:14.415754Z", [
            ("2026-Dec-23 00:00", "113.524630", "55.251565"),
            ("2026-Dec-23 01:00", "133.272797", "63.505948"),
            ("2026-Dec-23 02:00", "162.882040", "68.815687"),
            ("2026-Dec-23 03:00", "199.064288", "68.682161"),
        ]),
        ("whitbourne", "moon", "Moon (301) {source: DE441}", 306.45, 47.42, 0.050, "2026-12-22T18:11:14.868554Z", [
            ("2026-Dec-23 00:00", "112.393802", "54.776591"),
            ("2026-Dec-23 01:00", "131.664875", "63.176515"),
            ("2026-Dec-23 02:00", "160.731167", "68.770706"),
            ("2026-Dec-23 03:00", "197.138675", "68.996834"),
        ]),
    ]
    out: list[EphemerisSeries] = []
    for site_id, target, line, lon_e, lat, alt_km, rec_utc, rows in specs:
        env = _make_horizons_envelope(
            target_line=line, lon_e=lon_e, lat=lat, alt_km=alt_km, rows=rows,
            start_label="2026-Dec-23 00:00:00.0000", stop_label="2026-Dec-23 03:00:00.0000",
            received_utc=rec_utc,
        )
        out.append(parse_horizons_ephemeris(
            env,
            site_id=site_id,
            target_id=target,
            category="moon_dark_sky",
            cadence_seconds=3600,
            expected_target_number="10" if target == "sun" else "301",
            evidence_kind="retained",
            expires_utc=exp,
        ))
    return out


def _sim_full_night_series(site_id: str = "st-johns", *, received_utc: str = "2026-12-23T19:00:00Z") -> tuple[EphemerisSeries, EphemerisSeries]:
    """Synthetic labeled simulation night (2026-12-23T20:00Z..2026-12-24T12:00Z)."""
    start = datetime(2026, 12, 23, 20, 0, tzinfo=timezone.utc)
    sun_alts = [
        4.0, -2.0, -8.0, -14.0, -20.0, -26.0, -32.0, -36.0,
        -38.0, -36.0, -32.0, -26.0, -20.0, -14.0, -8.0, -2.0, 4.0,
    ]
    moon_alts = [
        18.0, 12.0, 6.0, 2.0, -2.0, -8.0, -16.0, -24.0,
        -30.0, -24.0, -16.0, -8.0, -2.0, 4.0, 10.0, 16.0, 22.0,
    ]
    sun_pts = tuple(
        SkyPoint(_utc_iso(start + timedelta(hours=i)), (240.0 + 10.0 * i) % 360.0, alt)
        for i, alt in enumerate(sun_alts)
    )
    moon_pts = tuple(
        SkyPoint(_utc_iso(start + timedelta(hours=i)), (90.0 + 8.0 * i) % 360.0, alt)
        for i, alt in enumerate(moon_alts)
    )
    sun_s = EphemerisSeries(
        series_id=f"sim-sun-{site_id}-2026-12-23",
        target_id="sun",
        title="Simulated Sun (night fixture)",
        category="moon_dark_sky",
        site_id=site_id,
        samples=sun_pts,
        cadence_seconds=3600,
        evidence_kind="simulation",
        provider_id="sim-planets-moon",
        provider_edition="sim-v1",
        revision="r1",
        received_utc=received_utc,
        expires_utc="2026-12-30T00:00:00Z",
    )
    moon_s = EphemerisSeries(
        series_id=f"sim-moon-{site_id}-2026-12-23",
        target_id="moon",
        title="Simulated Moon (night fixture)",
        category="moon_dark_sky",
        site_id=site_id,
        samples=moon_pts,
        cadence_seconds=3600,
        evidence_kind="simulation",
        provider_id="sim-planets-moon",
        provider_edition="sim-v1",
        revision="r1",
        received_utc=received_utc,
        expires_utc="2026-12-30T00:00:00Z",
    )
    return sun_s, moon_s


class PlanetsMoonAdapterTest(unittest.TestCase):
    def test_reproduces_retained_jupiter_two_sites_exact_and_freshness(self):
        series = load_retained_jupiter_series(DEFAULT_JUPITER_DIR)
        self.assertEqual([s.site_id for s in series], ["st-johns", "whitbourne"])

        # Compare every single one of the 22 rows against docs/experiments/18-jupiter-track/tracks.csv.
        tracks_path = Path(DEFAULT_JUPITER_DIR) / "tracks.csv"
        expected_rows: dict[tuple[str, str], tuple[float, float]] = {}
        with tracks_path.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                sid = "st-johns" if row["site"] == "stjohns" else row["site"]
                ts = row["utc"].replace("+00:00", "Z")
                expected_rows[(sid, ts)] = (float(row["azimuth_deg"]), float(row["elevation_deg"]))
        self.assertEqual(len(expected_rows), 22)

        for item in series:
            self.assertEqual(item.evidence_kind, "retained")
            self.assertEqual(item.provider_edition, "jup365_merged")
            self.assertEqual(item.metadata["source_version"], "1.2")
            self.assertTrue((item.earth_orientation or "").startswith("eop.261218.p270316"))
            self.assertEqual(len(item.samples), 11)
            self.assertIsNotNone(item.content_sha256)
            for pt in item.samples:
                exp_az, exp_alt = expected_rows[(item.site_id, pt.valid_utc)]
                self.assertAlmostEqual(pt.azimuth_deg, exp_az, delta=1e-9)
                self.assertAlmostEqual(pt.altitude_deg, exp_alt, delta=1e-9)

        # Default retained Jupiter has expires_utc=None => honestly stale in EventIndex.
        adapter_stale = PlanetsMoonAdapter(series, provider_id="pm-retained")
        self.assertIsInstance(adapter_stale, EventAdapter)
        idx_stale = default_event_index(extra_adapters=(adapter_stale,))
        res_stale = idx_stale.query(EventQuery(
            start_utc="2027-01-10T01:30:00Z",
            end_utc="2027-01-10T02:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            categories=("planets",),
            evidence_kinds=("retained",),
        ))
        self.assertEqual(res_stale["status"], "stale")
        self.assertEqual(res_stale["probability_claim_status"], "none")
        pm_unavail = [e for e in res_stale["unavailable_events"] if e["provider_id"] == "pm-retained"]
        self.assertEqual(len(pm_unavail), 1)
        self.assertIn("missing_expires", pm_unavail[0]["eligibility"]["reasons"])

        # With explicit caller-supplied policy expiry, EventIndex promotes it to ok and expires after policy date.
        series_exp = load_retained_jupiter_series(DEFAULT_JUPITER_DIR, expires_utc="2027-01-11T00:00:00Z", provider_id="pm-policy")
        idx_ok = EventIndex()
        idx_ok.register_adapter(PlanetsMoonAdapter(series_exp, provider_id="pm-policy"))
        res_ok = idx_ok.query(EventQuery(
            start_utc="2027-01-10T01:30:00Z",
            end_utc="2027-01-10T02:30:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            categories=("planets",),
            evidence_kinds=("retained",),
        ))
        self.assertEqual(res_ok["status"], "ok")
        evt = res_ok["events"][0]
        self.assertTrue(evt["crosses_local_midnight"])
        self.assertEqual(evt["valid_start_local"]["iso"], "2027-01-09T20:30:00-03:30")
        self.assertEqual(evt["valid_end_local"]["iso"], "2027-01-10T01:30:00-03:30")
        self.assertIn("Caller-supplied policy expiry", evt["attribution_note"])

        # Spot-check 01:30Z, 02:00Z, 02:30Z (23:00 NST Jan 9) bearings and endpoint peak flag.
        sj_rts = evt["metadata"]["site_analysis"]["st-johns"]["rise_transit_set"]
        self.assertFalse(sj_rts["has_gaps"])
        self.assertEqual(sj_rts["peak_sample"]["valid_utc"], "2027-01-10T05:00:00Z")
        self.assertFalse(sj_rts["peak_sample"]["is_bracketed_local_max"])
        sj_bearings = {b["valid_utc"]: b for b in evt["site_visibility"]["st-johns"]["bearings"]}
        wb_bearings = {b["valid_utc"]: b for b in evt["site_visibility"]["whitbourne"]["bearings"]}
        self.assertAlmostEqual(sj_bearings["2027-01-10T01:30:00Z"]["azimuth_deg"], 95.842, delta=0.001)
        self.assertAlmostEqual(sj_bearings["2027-01-10T02:00:00Z"]["altitude_deg"], 29.156, delta=0.001)
        self.assertEqual(sj_bearings["2027-01-10T02:30:00Z"]["local"]["iso"], "2027-01-09T23:00:00-03:30")
        self.assertAlmostEqual(wb_bearings["2027-01-10T04:00:00Z"]["altitude_deg"], 46.933, delta=0.001)

        # After policy expiry => expired.
        res_exp = idx_ok.query(EventQuery(
            start_utc="2027-01-10T01:30:00Z",
            end_utc="2027-01-10T02:30:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            as_of_utc="2027-01-12T00:00:00Z",
            categories=("planets",),
            evidence_kinds=("retained",),
        ))
        self.assertEqual(res_exp["status"], "expired")
        self.assertEqual(res_exp["events"], [])

    def test_second_real_date_dec23_sun_moon_phase_transit_and_expiry(self):
        series = _dec23_sun_moon_series()
        adapter = PlanetsMoonAdapter(series, provider_id="dec23-retained")
        idx = EventIndex()
        idx.register_adapter(adapter)

        res = idx.query(EventQuery(
            start_utc="2026-12-23T00:00:00Z",
            end_utc="2026-12-23T03:00:00Z",
            decision_cutoff_utc="2026-12-23T01:00:00Z",
            as_of_utc="2026-12-23T21:00:00Z",
            categories=("moon_dark_sky",),
            evidence_kinds=("retained",),
        ))
        self.assertEqual(res["status"], "ok")
        by_target = {e["target_id"]: e for e in res["events"]}
        self.assertEqual(set(by_target.keys()), {"sun", "moon", "dark-sky"})

        # Moon south meridian transit occurs ~3.4 min earlier at St. John's than Whitbourne.
        moon_meta = by_target["moon"]["metadata"]["site_analysis"]
        sj_t = moon_meta["st-johns"]["moon_phase_and_moonlight"]["rise_transit_set"]["transits"]
        wb_t = moon_meta["whitbourne"]["moon_phase_and_moonlight"]["rise_transit_set"]["transits"]
        self.assertEqual(len(sj_t), 1)
        self.assertEqual(len(wb_t), 1)
        self.assertEqual(sj_t[0]["direction"], "south")
        self.assertEqual(wb_t[0]["direction"], "south")
        self.assertTrue(sj_t[0]["valid_utc"].startswith("2026-12-23T02:28:"))
        self.assertTrue(wb_t[0]["valid_utc"].startswith("2026-12-23T02:31:"))
        self.assertEqual(sj_t[0]["local"]["local_date"], "2026-12-22")

        # Moon phase & illumination: waxing gibbous (~98.22% -> 98.49%).
        sj_phase = moon_meta["st-johns"]["moon_phase_and_moonlight"]["phase_summary"]
        self.assertEqual(sj_phase["status"], "available")
        self.assertEqual(sj_phase["trend"], "waxing")
        self.assertEqual(sj_phase["dominant_phase_name"], "waxing_gibbous")
        self.assertAlmostEqual(sj_phase["min_illumination_pct"], 98.22, delta=0.05)
        self.assertAlmostEqual(sj_phase["max_illumination_pct"], 98.49, delta=0.05)

        # Sun is well below -18° (astronomical darkness), Moon is above horizon => dark_moonlit (NOT moonless).
        dark_sj = by_target["dark-sky"]["metadata"]["dark_sky_windows"]["st-johns"]
        self.assertEqual(dark_sj["stargazing_windows"], [])
        self.assertEqual(len(dark_sj["moonlit_dark_windows"]), 1)
        self.assertEqual(dark_sj["summary_seconds"]["dark_moonlit"], 10800.0)
        self.assertEqual(dark_sj["summary_seconds"]["unknown"], 0.0)
        self.assertEqual(dark_sj["probability_claim_status"], "none")

        # After cache expiry => expired.
        exp = idx.query(EventQuery(
            start_utc="2026-12-23T00:00:00Z",
            end_utc="2026-12-23T03:00:00Z",
            decision_cutoff_utc="2026-12-23T01:00:00Z",
            as_of_utc="2026-12-30T00:00:00Z",
            categories=("moon_dark_sky",),
            evidence_kinds=("retained",),
        ))
        self.assertEqual(exp["status"], "expired")
        self.assertEqual(exp["events"], [])

        # Cutoff before 18:11Z receipt => excluded (never leaks into earlier decision).
        early = idx.query(EventQuery(
            start_utc="2026-12-23T00:00:00Z",
            end_utc="2026-12-23T03:00:00Z",
            decision_cutoff_utc="2026-12-22T18:00:00Z",
            categories=("moon_dark_sky",),
            evidence_kinds=("retained",),
        ))
        self.assertEqual(early["events"], [])
        self.assertEqual(early["deduplication"]["late_excluded_count"], 2)

    def test_full_night_twilight_and_moonless_stargazing_crossing_midnight(self):
        sun_s, moon_s = _sim_full_night_series("st-johns")
        dark = compute_dark_sky_windows(
            "st-johns",
            sun_s,
            moon_s,
            window_start_utc=sun_s.valid_start_utc,
            window_end_utc=sun_s.valid_end_utc,
        )
        self.assertEqual(dark["coverage_status"], "complete")
        self.assertFalse(dark["has_gaps"])
        self.assertEqual(dark["probability_claim_status"], "none")

        labels = {c["label"] for c in dark["twilight"]["threshold_crossings"]}
        self.assertEqual(labels, {
            "sunset", "civil_dusk", "nautical_dusk", "astronomical_dusk",
            "astronomical_dawn", "nautical_dawn", "civil_dawn", "sunrise",
        })
        # Astronomical darkness (alt < -18) runs ~23:40Z..08:20Z; Moon is below 0° ~23:30Z..08:20Z.
        self.assertEqual(len(dark["stargazing_windows"]), 1)
        sg = dark["stargazing_windows"][0]
        self.assertEqual(sg["window_kind"], "general_stargazing_moonless_dark")
        self.assertTrue(sg["crosses_local_midnight"])
        self.assertEqual(sg["start_local"]["local_date"], "2026-12-23")
        self.assertEqual(sg["end_local"]["local_date"], "2026-12-24")
        self.assertGreater(sg["duration_seconds"], 25000.0)

        # Simulation adapter never satisfies a 'provider' or 'retained' query.
        idx = EventIndex()
        idx.register_adapter(PlanetsMoonAdapter([sun_s, moon_s], provider_id="sim-pm"))
        prov = idx.query(EventQuery(
            start_utc="2026-12-23T20:00:00Z",
            end_utc="2026-12-24T12:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            categories=("moon_dark_sky",),
            evidence_kinds=("provider",),
        ))
        self.assertEqual(prov["status"], "coverage_missing")
        self.assertEqual(prov["events"], [])

    def test_suppresses_interpolation_across_missing_interval_planet_rts_and_horizon(self):
        # Planet rises AND crosses south meridian inside the missing 01:00Z..04:00Z gap!
        gapped_planet = EphemerisSeries(
            series_id="gapped-saturn-sj",
            target_id="saturn",
            title="Saturn (gapped fixture)",
            category="planets",
            site_id="st-johns",
            samples=(
                SkyPoint("2026-12-24T00:00:00Z", 150.0, -5.0),
                SkyPoint("2026-12-24T01:00:00Z", 160.0, -1.0),
                # GAP: 02:00Z and 03:00Z missing (rise and south transit hidden inside!)
                SkyPoint("2026-12-24T04:00:00Z", 195.0, 12.0),
                SkyPoint("2026-12-24T05:00:00Z", 210.0, 8.0),
            ),
            cadence_seconds=3600,
            max_gap_seconds=3600,
            evidence_kind="simulation",
            received_utc="2026-12-23T20:00:00Z",
            expires_utc="2026-12-30T00:00:00Z",
            valid_start_utc="2026-12-24T00:00:00Z",
            valid_end_utc="2026-12-24T05:00:00Z",
        )
        rts = compute_rise_transit_set(gapped_planet)
        self.assertTrue(rts["has_gaps"])
        self.assertEqual(rts["coverage_status"], "partial")
        self.assertEqual(rts["segment_count"], 2)
        # CRITICAL: NO interpolated rise or transit inside the missing interval!
        self.assertEqual(rts["rises"], [])
        self.assertEqual(rts["transits"], [])
        self.assertEqual(len(rts["unknown_intervals"]), 1)
        gap = rts["unknown_intervals"][0]
        self.assertEqual(gap["start_utc"], "2026-12-24T01:00:00Z")
        self.assertEqual(gap["end_utc"], "2026-12-24T04:00:00Z")
        self.assertEqual(gap["status"], "unavailable")
        self.assertEqual(gap["geometry"], "unknown")
        suppressed_kinds = {e["kind"] for e in rts["suppressed_events"]}
        self.assertTrue({"rise", "transit", "interval_unknown"}.issubset(suppressed_kinds))

        # Horizon intersection via gap_safe_site_visibility must NEVER bridge a missing interval.
        gapped_visible = EphemerisSeries(
            series_id="gapped-vis-sj",
            target_id="jupiter",
            title="Jupiter (gapped vis)",
            category="planets",
            site_id="st-johns",
            samples=(
                SkyPoint("2026-12-24T00:00:00Z", 100.0, 20.0),
                SkyPoint("2026-12-24T01:00:00Z", 110.0, 25.0),
                # GAP: 02:00Z missing
                SkyPoint("2026-12-24T03:00:00Z", 130.0, 30.0),
                SkyPoint("2026-12-24T04:00:00Z", 140.0, 28.0),
            ),
            cadence_seconds=3600,
            evidence_kind="simulation",
            received_utc="2026-12-23T20:00:00Z",
            expires_utc="2026-12-30T00:00:00Z",
        )
        horizon = HorizonProfile(
            site_id="st-johns",
            sectors=(HorizonSector(0.0, 360.0, 5.0, source="test-dem"),),
            source="test-dem",
        )
        vis = gap_safe_site_visibility(gapped_visible, horizon)
        self.assertEqual(vis["visibility_status"], "partial")
        self.assertTrue(vis["has_gaps"])
        self.assertEqual(len(vis["visibility_intervals"]), 2)
        self.assertEqual(vis["visibility_intervals"][0]["end_utc"], "2026-12-24T01:00:00Z")
        self.assertEqual(vis["visibility_intervals"][1]["start_utc"], "2026-12-24T03:00:00Z")
        self.assertEqual(vis["unknown_intervals"][0]["start_utc"], "2026-12-24T01:00:00Z")
        self.assertEqual(vis["unknown_intervals"][0]["end_utc"], "2026-12-24T03:00:00Z")
        self.assertIn("missing_ephemeris_interval", vis["missing_reasons"])

    def test_suppresses_interpolation_across_twilight_moon_phase_and_dark_sky_gaps(self):
        sun_full, moon_full = _sim_full_night_series("st-johns")
        # Remove 22:00Z, 23:00Z from Sun (spans nautical & astronomical dusk!)
        sun_gapped = EphemerisSeries(
            **{
                **sun_full.__dict__,
                "series_id": "sim-sun-gapped",
                "samples": tuple(p for p in sun_full.samples if p.valid_utc not in (
                    "2026-12-23T22:00:00Z", "2026-12-23T23:00:00Z",
                )),
            }
        )
        tw = compute_twilight_windows(sun_gapped)
        self.assertTrue(tw["has_gaps"])
        self.assertEqual(tw["coverage_status"], "partial")
        dusk_labels = {c["label"] for c in tw["threshold_crossings"]}
        self.assertNotIn("nautical_dusk", dusk_labels)
        self.assertNotIn("astronomical_dusk", dusk_labels)
        suppressed_labels = {c["label"] for c in tw["suppressed_crossings"]}
        self.assertTrue({"nautical_dusk", "astronomical_dusk"}.issubset(suppressed_labels))
        unknown_tw = [iv for iv in tw["intervals"] if iv["band"] == "unknown"]
        self.assertEqual(len(unknown_tw), 1)
        self.assertEqual(unknown_tw[0]["start_utc"], "2026-12-23T21:00:00Z")
        self.assertEqual(unknown_tw[0]["end_utc"], "2026-12-24T00:00:00Z")

        # Moon phase samples at missing Sun timestamps stay unknown (never interpolated).
        moon_info = compute_moon_phase_and_moonlight(moon_full, sun_gapped)
        phase_by_utc = {row["valid_utc"]: row for row in moon_info["phase_samples"]}
        for missing_ts in ("2026-12-23T22:00:00Z", "2026-12-23T23:00:00Z"):
            self.assertEqual(phase_by_utc[missing_ts]["status"], "unavailable")
            self.assertIsNone(phase_by_utc[missing_ts]["illumination_fraction"])
            self.assertEqual(phase_by_utc[missing_ts]["phase_name"], "unknown")
        self.assertEqual(moon_info["phase_summary"]["status"], "partial")
        self.assertEqual(moon_info["phase_summary"]["unknown_sample_count"], 2)

        # Dark-sky windows keep the entire missing Sun interval (21:00Z..00:00Z)
        # explicitly unknown, split where the Moon sets at 23:30Z so moon_state is preserved.
        dark = compute_dark_sky_windows(
            "st-johns",
            sun_gapped,
            moon_full,
            window_start_utc=sun_full.valid_start_utc,
            window_end_utc=sun_full.valid_end_utc,
        )
        self.assertTrue(dark["has_gaps"])
        self.assertEqual(
            [(w["start_utc"], w["end_utc"], w["moon_state"]) for w in dark["unknown_windows"]],
            [
                ("2026-12-23T21:00:00Z", "2026-12-23T23:30:00Z", "moonlit"),
                ("2026-12-23T23:30:00Z", "2026-12-24T00:00:00Z", "moon_below_horizon"),
            ],
        )
        self.assertEqual(dark["summary_seconds"]["unknown"], 10800.0)

        # Leading/trailing/empty gaps.
        leading_trailing = EphemerisSeries(
            series_id="lead-trail",
            target_id="mars",
            title="Mars (edge gaps)",
            category="planets",
            site_id="st-johns",
            samples=(SkyPoint("2026-12-24T03:00:00Z", 120.0, 20.0),),
            cadence_seconds=3600,
            evidence_kind="simulation",
            valid_start_utc="2026-12-24T00:00:00Z",
            valid_end_utc="2026-12-24T06:00:00Z",
        )
        seg_lt = segment_ephemeris_track(leading_trailing)
        self.assertEqual([g["kind"] for g in seg_lt["gaps"]], ["leading", "trailing"])

        empty_s = EphemerisSeries(
            series_id="empty-jupiter",
            target_id="jupiter",
            title="Jupiter (empty)",
            category="planets",
            site_id="st-johns",
            samples=(),
            cadence_seconds=1800,
            evidence_kind="unknown",
            valid_start_utc="2026-12-24T00:00:00Z",
            valid_end_utc="2026-12-24T02:00:00Z",
        )
        seg_e = segment_ephemeris_track(empty_s)
        self.assertEqual(seg_e["coverage_status"], "unavailable")
        self.assertEqual(seg_e["segments"], [])
        self.assertEqual(seg_e["gaps"][0]["kind"], "empty")

    def test_horizons_parser_validation_and_na_rows(self):
        # Actual reversed-longitude response in #18 must be rejected.
        rev_doc = json.loads((Path(DEFAULT_JUPITER_DIR) / "reversed.json").read_text(encoding="utf-8"))
        with self.assertRaises(EventIndexError) as ctx:
            parse_horizons_ephemeris(
                rev_doc,
                site_id="st-johns",
                target_id="jupiter",
                category="planets",
                expected_target_number="599",
            )
        self.assertEqual(ctx.exception.code, "horizons_site_mismatch")

        # n.a. row is preserved as missing_rows and splits the series rather than interpolating.
        na_env = _make_horizons_envelope(
            target_line="Jupiter (599) {source: jup365_merged}",
            lon_e=307.29, lat=47.56, alt_km=0.050,
            rows=[
                ("2026-Dec-24 00:00", "90.0", "10.0"),
                ("2026-Dec-24 01:00", "n.a.", "n.a."),
                ("2026-Dec-24 02:00", "110.0", "20.0"),
            ],
            start_label="2026-Dec-24 00:00:00.0000",
            stop_label="2026-Dec-24 02:00:00.0000",
        )
        na_series = parse_horizons_ephemeris(
            na_env, site_id="st-johns", target_id="jupiter", category="planets", expected_target_number="599"
        )
        self.assertEqual(len(na_series.missing_rows), 1)
        seg = segment_ephemeris_track(na_series)
        self.assertEqual(seg["coverage_status"], "partial")
        self.assertEqual(len(seg["segments"]), 2)
        self.assertEqual(seg["gaps"][0]["start_utc"], "2026-12-24T00:00:00Z")
        self.assertEqual(seg["gaps"][0]["end_utc"], "2026-12-24T02:00:00Z")

        # Error envelope, wrong target, missing AIRLESS, duplicate timestamp.
        with self.assertRaises(EventIndexError):
            parse_horizons_ephemeris(
                {"response": {"error": "bad", "signature": {"version": "1.2", "source": "NASA/JPL Horizons API"}}},
                site_id="st-johns", target_id="jupiter", category="planets",
            )
        with self.assertRaises(EventIndexError):
            parse_horizons_ephemeris(na_env, site_id="st-johns", target_id="mars", category="planets", expected_target_number="499")
        with self.assertRaises(EventIndexError):
            parse_horizons_ephemeris(
                _make_horizons_envelope(
                    target_line="Jupiter (599) {source: test}",
                    lon_e=307.29, lat=47.56, alt_km=0.050,
                    rows=[("2026-Dec-24 00:00", "90.0", "10.0"), ("2026-Dec-24 00:00", "91.0", "11.0")],
                    start_label="2026-Dec-24 00:00:00.0000", stop_label="2026-Dec-24 01:00:00.0000",
                ),
                site_id="st-johns", target_id="jupiter", category="planets",
            )

    def test_cutoff_isolation_site_isolation_and_no_silent_fallback(self):
        # At 2026-12-23T21:00Z cutoff, late Sun (received 21:30Z) must NOT contaminate earlier Moon/dark-sky.
        sun_late, moon_early = _sim_full_night_series("st-johns", received_utc="2026-12-23T21:30:00Z")
        moon_early = EphemerisSeries(**{**moon_early.__dict__, "received_utc": "2026-12-23T20:00:00Z"})
        idx = EventIndex()
        idx.register_adapter(PlanetsMoonAdapter([sun_late, moon_early], provider_id="cutoff-test"))
        res = idx.query(EventQuery(
            start_utc="2026-12-23T20:00:00Z",
            end_utc="2026-12-24T12:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            categories=("moon_dark_sky",),
            evidence_kinds=("simulation",),
        ))
        by_target = {e["target_id"]: e for e in res["events"]}
        self.assertNotIn("sun", by_target)
        moon_phase = by_target["moon"]["metadata"]["site_analysis"]["st-johns"]["moon_phase_and_moonlight"]["phase_summary"]
        self.assertEqual(moon_phase["status"], "unknown")
        dark_sj = by_target["dark-sky"]["metadata"]["dark_sky_windows"]["st-johns"]
        self.assertEqual(dark_sj["stargazing_windows"], [])
        self.assertEqual(dark_sj["coverage_status"], "unavailable")
        self.assertIn("missing_sun_series", dark_sj["unknown_windows"][0]["reason"])
        self.assertEqual(res["deduplication"]["late_excluded_count"], 1)

        # Replay at 2026-12-23T21:00Z asking for planets on Dec 23/24 must NOT fall back to Jan 10 Jupiter.
        jup = load_retained_jupiter_series(DEFAULT_JUPITER_DIR, expires_utc="2027-01-11T00:00:00Z")
        idx_j = EventIndex()
        idx_j.register_adapter(PlanetsMoonAdapter(jup, provider_id="jup-only"))
        miss = idx_j.query(EventQuery(
            start_utc="2026-12-23T21:00:00Z",
            end_utc="2026-12-24T06:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            categories=("planets",),
            evidence_kinds=("retained",),
        ))
        self.assertEqual(miss["status"], "coverage_missing")
        self.assertEqual(miss["events"], [])

        # Cross-site Sun+Moon combination is strictly rejected.
        sun_wb, _ = _sim_full_night_series("whitbourne")
        with self.assertRaises(EventIndexError) as ctx:
            compute_moon_phase_and_moonlight(moon_early, sun_wb)
        self.assertEqual(ctx.exception.code, "site_mismatch")
        with self.assertRaises(EventIndexError):
            compute_dark_sky_windows(
                "st-johns", sun_wb, moon_early,
                window_start_utc="2026-12-23T20:00:00Z", window_end_utc="2026-12-24T12:00:00Z",
            )

        # Mixed evidence_kinds inside one adapter instance rejected.
        with self.assertRaises(EventIndexError) as mix_ctx:
            PlanetsMoonAdapter([jup[0], moon_early], provider_id="mixed")
        self.assertEqual(mix_ctx.exception.code, "mixed_evidence_kinds")

        # Unknown site rejected.
        with self.assertRaises(EventIndexError):
            PlanetsMoonAdapter([EphemerisSeries(
                series_id="priv", target_id="mars", title="Mars", category="planets",
                site_id="private-backyard", samples=(SkyPoint("2026-12-24T00:00:00Z", 90.0, 10.0),),
                cadence_seconds=3600, evidence_kind="simulation",
            )])

        # Private coordinate keys rejected in metadata.
        with self.assertRaises(EventIndexError):
            EphemerisSeries(
                series_id="bad-meta", target_id="mars", title="Mars", category="planets",
                site_id="st-johns", samples=(SkyPoint("2026-12-24T00:00:00Z", 90.0, 10.0),),
                cadence_seconds=3600, evidence_kind="simulation",
                metadata={"latitude": 47.123456},
            )

    def test_missing_local_cache_returns_unavailable_without_fixture_fallback(self):
        with patch(
            "poc.map.server.avalon.planets_moon_adapter.m4_sky_sample",
            return_value={"status": "unavailable", "reason": "cache missing", "record": None},
        ):
            series, status = load_retained_sun_moon_series()
            self.assertEqual(series, [])
            self.assertEqual(status, {
                "sun:st-johns": "unavailable",
                "sun:whitbourne": "unavailable",
                "moon:st-johns": "unavailable",
                "moon:whitbourne": "unavailable",
            })

            adapter, full_status = build_retained_planets_moon_adapter(include_jupiter=False, include_sun_moon=True)
            idx = EventIndex()
            idx.register_adapter(adapter)
            res = idx.query(EventQuery(
                start_utc="2026-12-23T00:00:00Z",
                end_utc="2026-12-23T03:00:00Z",
                decision_cutoff_utc="2026-12-23T01:00:00Z",
                categories=("moon_dark_sky",),
                evidence_kinds=("retained",),
            ))
            self.assertEqual(res["status"], "coverage_missing")
            self.assertEqual(res["events"], [])
            self.assertEqual(full_status["sun:st-johns"], "unavailable")

        # Register helper works cleanly on EventIndex.
        idx_reg = EventIndex()
        with patch(
            "poc.map.server.avalon.planets_moon_adapter.m4_sky_sample",
            return_value={"status": "unavailable", "reason": "cache missing", "record": None},
        ):
            reg_status = register_planets_moon_adapter(idx_reg, provider_id="pm-reg")
        self.assertEqual(reg_status["jupiter:st-johns"], "loaded")
        self.assertEqual(reg_status["jupiter:whitbourne"], "loaded")
        self.assertEqual(reg_status["sun:st-johns"], "unavailable")
        self.assertIsNotNone(idx_reg.registry.get("pm-reg"))


if __name__ == "__main__":
    unittest.main()
