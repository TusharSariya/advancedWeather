"""Offline unit tests for local-state Horizons 2-week & SWPC OVATION adapters (#888).

All fixtures are synthetic and written to temporary directories. No test ever
reads ``~/.local/state``, commits raw provider payloads, or makes outbound
network calls.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

from avalon.event_geometry import PUBLIC_SITES
from avalon.event_index import EventIndexError, EventQuery, default_event_index
from avalon.local_ephemeris import (
    ENV_DISABLE_LOCAL_EPHEMERIS,
    ENV_EPHEMERIS_DIR,
    HORIZONS_TARGETS,
    LOCAL_HORIZONS_PROVIDER_ID,
    LOCAL_OVATION_PROVIDER_ID,
    parse_horizons_csv_document,
    resolve_local_ephemeris_dir,
)
from avalon.refresh_ephemeris import _atomic_write_json, build_horizons_url, main as refresh_main


def _make_horizons_doc(
    target_id: str,
    site_id: str,
    rows: list[tuple[str, str, str, str, str]],
    *,
    start_hdr: str = "2026-Dec-23 19:00:00.0000",
    stop_hdr: str = "2026-Dec-24 12:00:00.0000",
    step: str = "60 minutes",
    fetched_utc: str = "2026-12-23T19:14:00Z",
    refraction: str = "NO (AIRLESS)",
    signature_source: str = "NASA/JPL Horizons API",
    lon_override: float | None = None,
    use_negative_lon: bool = False,
    error: str | None = None,
    include_markers: bool = True,
) -> dict:
    """Build a synthetic 16-column Horizons JSON response matching the live schema."""
    naif_id, label = HORIZONS_TARGETS[target_id]
    site = PUBLIC_SITES[site_id]
    lon_val = lon_override if lon_override is not None else (
        site.longitude_deg if use_negative_lon else (site.longitude_deg % 360.0)
    )
    alt_km = site.height_m / 1000.0
    lines = [
        f"Target body name: {label} ({naif_id}) {{source: synth_eph_v1}}",
        f"Start time      : A.D. {start_hdr} UT",
        f"Stop  time      : A.D. {stop_hdr} UT",
        f"Step-size       : {step}",
        f"Center geodetic : {lon_val:.4f},{site.latitude_deg:.4f},{alt_km:.3f} {{E-lon(deg),Lat(deg),Alt(km)}}",
        f"Atmos refraction: {refraction}",
        "EOP file        : eop.synth.test",
        "Date__(UT)__HR:MN, , , R.A._(ICRF), DEC_(ICRF), Azi_(a-app), Elev_(a-app), APmag, S-brt, Illu%, delta, deldot, S-O-T,/r, S-T-O,",
    ]
    if include_markers:
        lines.append("$$SOE")
    for ts, az, el, mag, illu in rows:
        lines.append(
            f" {ts}, ,m, 148.99, 13.54, {az}, {el}, {mag}, 5.49, {illu}, 4.70, -22.2, 125.1,/L, 8.6,"
        )
    if include_markers:
        lines.append("$$EOE")
    doc: dict = {
        "signature": {"version": "1.2", "source": signature_source},
        "result": "\n".join(lines),
        "_fetched_utc": fetched_utc,
    }
    if error is not None:
        doc["error"] = error
    return doc


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload), encoding="utf-8")


def _build_synthetic_cache_dir(base: Path) -> None:
    """Populate a synthetic temp dir with Sun, Moon, Jupiter, and OVATION fixtures."""
    # Night of 2026-12-23 in America/St_Johns (UTC-03:30):
    # 2026-12-23 22:00Z..2026-12-24 09:00Z has Sun <= -18 deg.
    sun_rows = [
        ("2026-Dec-23 20:00", "220.0", "1.0", "-26.7", "100.0"),
        ("2026-Dec-23 22:00", "250.0", "-18.5", "n.a.", "n.a."),
        ("2026-Dec-23 23:00", "265.0", "-28.0", "n.a.", "n.a."),
        ("2026-Dec-24 00:00", "280.0", "-38.0", "n.a.", "n.a."),
        ("2026-Dec-24 01:00", "295.0", "-48.0", "n.a.", "n.a."),
        ("2026-Dec-24 02:00", "315.0", "-55.0", "n.a.", "n.a."),
        ("2026-Dec-24 03:00", "345.0", "-62.0", "n.a.", "n.a."),
        ("2026-Dec-24 04:00", "10.0", "-64.0", "n.a.", "n.a."),
        ("2026-Dec-24 09:00", "105.0", "-19.0", "n.a.", "n.a."),
        ("2026-Dec-24 10:00", "115.0", "-8.0", "n.a.", "n.a."),
    ]
    moon_rows = [
        ("2026-Dec-23 22:00", "85.0", "-5.0", "-8.1", "42.0"),
        ("2026-Dec-23 23:00", "95.0", "-1.0", "-8.1", "42.2"),
        ("2026-Dec-24 00:00", "105.0", "8.0", "-8.2", "42.5"),
        ("2026-Dec-24 01:00", "115.0", "18.0", "-8.2", "42.8"),
        ("2026-Dec-24 02:00", "128.0", "28.0", "-8.3", "43.1"),
        ("2026-Dec-24 03:00", "145.0", "35.0", "-8.3", "43.3"),
        ("2026-Dec-24 04:00", "165.0", "40.0", "-8.4", "43.5"),
        ("2026-Dec-24 09:00", "260.0", "5.0", "-8.4", "43.8"),
    ]
    # Jupiter has an explicit n.a. row at 03:00Z (must remain a gap, never interpolated).
    jupiter_rows = [
        ("2026-Dec-23 22:00", "45.0", "-12.0", "-2.35", "99.4"),
        ("2026-Dec-24 01:00", "77.0", "6.8", "-2.35", "99.4"),
        ("2026-Dec-24 02:00", "88.5", "16.9", "-2.36", "99.4"),
        ("2026-Dec-24 03:00", "n.a.", "n.a.", "n.a.", "n.a."),
        ("2026-Dec-24 04:00", "112.8", "36.8", "-2.36", "99.4"),
    ]
    for site_id in ("st-johns", "whitbourne"):
        _write_json(
            base / f"horizons-sun-{site_id}-20261223-20261224.json",
            _make_horizons_doc("sun", site_id, sun_rows),
        )
        _write_json(
            base / f"horizons-moon-{site_id}-20261223-20261224.json",
            _make_horizons_doc("moon", site_id, moon_rows),
        )
        _write_json(
            base / f"horizons-jupiter-{site_id}-20261223-20261224.json",
            _make_horizons_doc("jupiter", site_id, jupiter_rows, use_negative_lon=(site_id == "whitbourne")),
        )

    # Synthetic OVATION grid: native 0 overhead at St. John's (307E, 48N),
    # positive 12% in northern sky (307E, 55N). Whitbourne overhead omitted -> unavailable.
    ovation_doc = {
        "Observation Time": "2026-12-23T19:12:00Z",
        "Forecast Time": "2026-12-23T20:13:00Z",
        "Data Format": "[Longitude, Latitude, Aurora]",
        "type": "MultiPoint",
        "_fetched_utc": "2026-12-23T19:17:00Z",
        "coordinates": [
            [307, 48, 0],
            [307, 55, 12],
            [306, 54, 4],
            [306, 55, 12],
        ],
    }
    _write_json(base / "swpc-ovation-live.json", ovation_doc)


class LocalEphemerisTests(unittest.TestCase):
    def test_resolve_dir_precedence_and_disable_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "cache"
            d.mkdir()
            missing = Path(tmp) / "missing"

            # Explicit dir wins; missing explicit dir never falls back.
            with patch.dict(os.environ, {ENV_DISABLE_LOCAL_EPHEMERIS: "1"}, clear=False):
                self.assertEqual(resolve_local_ephemeris_dir(d), d)
                self.assertIsNone(resolve_local_ephemeris_dir(missing))

            # Disable env suppresses ENV_EPHEMERIS_DIR and default.
            with patch.dict(
                os.environ,
                {ENV_DISABLE_LOCAL_EPHEMERIS: "1", ENV_EPHEMERIS_DIR: str(d)},
                clear=False,
            ):
                self.assertIsNone(resolve_local_ephemeris_dir())

            # ENV_EPHEMERIS_DIR works when not disabled; missing env dir never falls back.
            with patch.dict(
                os.environ,
                {ENV_DISABLE_LOCAL_EPHEMERIS: "", ENV_EPHEMERIS_DIR: str(d)},
                clear=False,
            ):
                self.assertEqual(resolve_local_ephemeris_dir(), d)
            with patch.dict(
                os.environ,
                {ENV_DISABLE_LOCAL_EPHEMERIS: "", ENV_EPHEMERIS_DIR: str(missing)},
                clear=False,
            ):
                self.assertIsNone(resolve_local_ephemeris_dir())

    def test_parse_horizons_rejects_invalid_inputs(self):
        valid_rows = [("2026-Dec-24 02:00", "88.5", "16.9", "-2.36", "99.4")]
        bad_cases = [
            ("horizons_error", _make_horizons_doc("jupiter", "st-johns", valid_rows, error="bad request")),
            (
                "invalid_horizons_signature",
                _make_horizons_doc("jupiter", "st-johns", valid_rows, signature_source="Other"),
            ),
            ("horizons_target_mismatch", _make_horizons_doc("mars", "st-johns", valid_rows)),
            (
                "horizons_site_mismatch",
                _make_horizons_doc("jupiter", "st-johns", valid_rows, lon_override=12.0),
            ),
            (
                "horizons_convention_mismatch",
                _make_horizons_doc("jupiter", "st-johns", valid_rows, refraction="YES (REFRACTED)"),
            ),
            (
                "horizons_missing_markers",
                _make_horizons_doc("jupiter", "st-johns", valid_rows, include_markers=False),
            ),
            (
                "horizons_angle_out_of_range",
                _make_horizons_doc("jupiter", "st-johns", [("2026-Dec-24 02:00", "400.0", "10.0", "-2.0", "99.0")]),
            ),
            (
                "horizons_empty_table",
                _make_horizons_doc("jupiter", "st-johns", [("2026-Dec-24 02:00", "n.a.", "n.a.", "n.a.", "n.a.")]),
            ),
            (
                "duplicate_timestamp",
                _make_horizons_doc(
                    "jupiter",
                    "st-johns",
                    [
                        ("2026-Dec-24 02:00", "88.5", "16.9", "-2.36", "99.4"),
                        ("2026-Dec-24 02:00", "89.0", "17.5", "-2.36", "99.4"),
                    ],
                ),
            ),
        ]
        for expected_code, doc in bad_cases:
            with self.subTest(expected_code=expected_code):
                with self.assertRaises(EventIndexError) as ctx:
                    parse_horizons_csv_document(
                        doc,
                        site_id="st-johns",
                        target_id="jupiter",
                        received_utc="2026-12-23T19:14:00Z",
                    )
                self.assertEqual(ctx.exception.code, expected_code)

        # Unknown target/site.
        with self.assertRaises(EventIndexError):
            parse_horizons_csv_document(
                _make_horizons_doc("jupiter", "st-johns", valid_rows),
                site_id="nonexistent-site",
                target_id="jupiter",
                received_utc="2026-12-23T19:14:00Z",
            )

    def test_synthetic_end_to_end_planets_moon_aurora_and_privacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            _build_synthetic_cache_dir(cache)

            # Audit hook: forbid any outbound socket connect during load/query.
            # (sys.addaudithook cannot be removed, so use a context guard flag.)
            guard = {"active": True}

            def _scoped_audit(event: str, args: tuple) -> None:
                if guard["active"] and event in ("socket.connect", "socket.getaddrinfo"):
                    raise AssertionError(f"Unexpected network call: {event} {args}")

            sys.addaudithook(_scoped_audit)
            try:
                index = default_event_index(ephemeris_dir=cache)
                res = index.query(
                    EventQuery(
                        start_utc="2026-12-23T19:15:00Z",
                        end_utc="2026-12-24T12:00:00Z",
                        decision_cutoff_utc="2026-12-23T20:00:00Z",
                        as_of_utc="2026-12-23T20:00:00Z",
                    )
                )
            finally:
                guard["active"] = False

            by_id = {ev["event_id"]: ev for ev in res["events"]}
            self.assertIn(f"{LOCAL_HORIZONS_PROVIDER_ID}-jupiter-2026-12-23", by_id)
            self.assertIn(f"{LOCAL_HORIZONS_PROVIDER_ID}-dark-sky-2026-12-23", by_id)
            self.assertIn(f"{LOCAL_OVATION_PROVIDER_ID}-20261223T1912Z", by_id)

            # Jupiter: 2 separate windows around the n.a. gap at 03:00Z (no interpolation).
            jup = by_id[f"{LOCAL_HORIZONS_PROVIDER_ID}-jupiter-2026-12-23"]
            self.assertEqual(jup["evidence_kind"], "retained")
            self.assertIsNone(jup["release_utc"])
            self.assertEqual(jup["metadata"]["probability_claim_status"], "none")
            self.assertFalse(jup["metadata"]["interpolation_across_gaps"])
            self.assertEqual(len(jup["metadata"]["sites"]["st-johns"]["windows"]), 2)
            self.assertEqual(jup["metadata"]["sites"]["st-johns"]["missing_row_count"], 1)
            self.assertTrue(jup["crosses_local_midnight"])
            # Sky tracks surface via site_visibility bearings with St. John's display mirror.
            bearings = jup["site_visibility"]["st-johns"]["bearings"]
            self.assertEqual(len(bearings), 2)
            self.assertEqual(bearings[0]["local"]["zone"], "NST")
            self.assertEqual(bearings[0]["local"]["offset"], "-03:30")

            # Dark-sky & Moon: moonless sub-window (22:00Z..23:00Z) separated from moonlit.
            # Sky-target bearings represent overhead dark-sky zenith (alt 90 deg, az 0 deg);
            # actual Moon altitude/azimuth samples are preserved in metadata.
            dark = by_id[f"{LOCAL_HORIZONS_PROVIDER_ID}-dark-sky-2026-12-23"]
            self.assertTrue(dark["metadata"]["has_moonless_window"])
            self.assertFalse(dark["metadata"]["is_full_moon_night"])
            self.assertEqual(dark["metadata"]["sky_target_kind"], "overhead_zenith")
            sj_dark = dark["metadata"]["sites"]["st-johns"]
            self.assertEqual(len(sj_dark["moonless_dark_windows"]), 1)
            self.assertEqual(sj_dark["moonless_dark_windows"][0]["start_utc"], "2026-12-23T22:00:00Z")
            self.assertEqual(sj_dark["moon_illumination"]["max_illumination_pct"], 43.8)
            dark_bearings = dark["site_visibility"]["st-johns"]["bearings"]
            self.assertTrue(len(dark_bearings) == sj_dark["dark_sample_count"])
            self.assertEqual(dark_bearings[0]["altitude_deg"], 90.0)
            self.assertEqual(dark_bearings[0]["azimuth_deg"], 0.0)
            self.assertEqual(dark_bearings[0]["compass"], "N")
            moon_bearings = dark["metadata"]["moon_bearings_by_site"]["st-johns"]
            self.assertEqual(moon_bearings[0]["compass"], "E")
            self.assertEqual(moon_bearings[0]["azimuth_deg"], 85.0)
            self.assertEqual(moon_bearings[0]["altitude_deg"], -5.0)

            # Aurora OVATION: native_zero distinct from positive and missing.
            aur = by_id[f"{LOCAL_OVATION_PROVIDER_ID}-20261223T1912Z"]
            self.assertEqual(aur["evidence_kind"], "retained")
            self.assertIsNone(aur["release_utc"])
            self.assertEqual(aur["expires_utc"], "2026-12-23T20:43:00Z")
            self.assertEqual(aur["metadata"]["probability_claim_status"], "uncalibrated-withheld")
            sj_aur = aur["metadata"]["sites"]["st-johns"]
            self.assertEqual(sj_aur["overhead"]["value_status"], "native_zero")
            self.assertEqual(sj_aur["overhead"]["ovation_probability_pct"], 0)
            self.assertEqual(sj_aur["northern_sky_52_57n"]["value_status"], "positive")
            self.assertEqual(sj_aur["northern_sky_52_57n"]["ovation_probability_pct"], 12)
            # Closest longitude tie-break prefers 307E over 306E at equal 12%.
            self.assertEqual(sj_aur["northern_sky_52_57n"]["cell_native_longitude_deg"], 307.0)
            self.assertTrue(len(aur["site_visibility"]["st-johns"]["bearings"]) == 1)

            # Privacy: no raw provider headers/CSV markers or private text leaked.
            serialized = json.dumps(res)
            self.assertNotIn("Center geodetic", serialized)
            self.assertNotIn("$$SOE", serialized)
            self.assertNotIn("$$EOE", serialized)
            self.assertNotIn("_fetched_utc", serialized)

            # Expired OVATION after Forecast Time + 30 min -> excluded from active events.
            exp = index.query(
                EventQuery(
                    start_utc="2026-12-23T19:15:00Z",
                    end_utc="2026-12-24T12:00:00Z",
                    decision_cutoff_utc="2026-12-23T21:00:00Z",
                    as_of_utc="2026-12-23T21:00:00Z",
                )
            )
            self.assertNotIn(
                f"{LOCAL_OVATION_PROVIDER_ID}-20261223T1912Z",
                {e["event_id"] for e in exp["events"]},
            )
            self.assertIn(
                f"{LOCAL_OVATION_PROVIDER_ID}-20261223T1912Z",
                {e["event_id"] for e in exp["unavailable_events"]},
            )

            # Causal replay: decision_cutoff before received_utc excludes all local editions.
            past = index.query(
                EventQuery(
                    start_utc="2026-12-23T19:15:00Z",
                    end_utc="2026-12-24T12:00:00Z",
                    decision_cutoff_utc="2026-12-23T19:00:00Z",
                    as_of_utc="2026-12-23T19:00:00Z",
                )
            )
            self.assertEqual(
                [e["event_id"] for e in past["events"] if e["provider_id"].startswith("local-")],
                [],
            )

    def test_malformed_and_missing_files_skip_safely(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / "horizons-jupiter-st-johns-20261223-20261224.json").write_text("{broken", encoding="utf-8")
            (cache / "swpc-ovation-live.json").write_text(
                json.dumps(
                    {
                        "Observation Time": "2026-12-23T20:00:00Z",
                        "Forecast Time": "2026-12-23T19:00:00Z",  # reversed!
                        "coordinates": [[307, 48, 1]],
                    }
                ),
                encoding="utf-8",
            )
            idx = default_event_index(ephemeris_dir=cache)
            res = idx.query(
                EventQuery(
                    start_utc="2026-12-23T19:15:00Z",
                    end_utc="2026-12-24T12:00:00Z",
                    decision_cutoff_utc="2026-12-23T20:00:00Z",
                )
            )
            self.assertEqual(
                [e["event_id"] for e in res["events"] if e["provider_id"].startswith("local-")],
                [],
            )

    def test_include_local_state_false_excludes_local_adapters(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            _build_synthetic_cache_dir(cache)
            idx = default_event_index(include_local_state=False, ephemeris_dir=cache)
            res = idx.query(
                EventQuery(
                    start_utc="2026-12-23T19:15:00Z",
                    end_utc="2026-12-24T12:00:00Z",
                    decision_cutoff_utc="2026-12-23T20:00:00Z",
                )
            )
            self.assertEqual(
                [e["event_id"] for e in res["events"] if e["provider_id"].startswith("local-")],
                [],
            )

    def test_latest_received_horizons_file_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            sun_rows = [("2026-Dec-24 02:00", "315.0", "-55.0", "n.a.", "n.a.")]
            _write_json(
                cache / "horizons-sun-st-johns-20261223-20261224.json",
                _make_horizons_doc("sun", "st-johns", sun_rows),
            )
            _write_json(
                cache / "horizons-jupiter-st-johns-20261223-20261224a.json",
                _make_horizons_doc(
                    "jupiter",
                    "st-johns",
                    [("2026-Dec-24 02:00", "88.0", "15.0", "-2.20", "99.0")],
                    fetched_utc="2026-12-23T19:10:00Z",
                ),
            )
            _write_json(
                cache / "horizons-jupiter-st-johns-20261223-20261224b.json",
                _make_horizons_doc(
                    "jupiter",
                    "st-johns",
                    [("2026-Dec-24 02:00", "88.5", "22.5", "-2.40", "99.4")],
                    fetched_utc="2026-12-23T19:20:00Z",
                ),
            )
            idx = default_event_index(ephemeris_dir=cache)
            res = idx.query(
                EventQuery(
                    start_utc="2026-12-24T00:00:00Z",
                    end_utc="2026-12-24T05:00:00Z",
                    decision_cutoff_utc="2026-12-23T20:00:00Z",
                )
            )
            jup = [e for e in res["events"] if e["target_id"] == "jupiter"][0]
            self.assertEqual(jup["metadata"]["peak_altitude_deg"], 22.5)
            self.assertEqual(jup["received_utc"], "2026-12-23T19:20:00Z")

    def test_refresh_cli_dry_run_and_atomic_write_modes(self):
        from datetime import datetime, timezone

        url = build_horizons_url(
            "jupiter",
            "st-johns",
            datetime(2026, 12, 23, 19, 0, tzinfo=timezone.utc),
            datetime(2026, 12, 24, 19, 0, tzinfo=timezone.utc),
        )
        self.assertIn("ssd.jpl.nasa.gov/api/horizons.api", url)
        self.assertIn("AIRLESS", url)

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "private-cache"
            rc = refresh_main(["--out-dir", str(out_dir), "--days", "2", "--dry-run"])
            self.assertEqual(rc, 0)
            self.assertFalse(out_dir.exists())

            dest = out_dir / "sample.json"
            _atomic_write_json(dest, {"ok": True, "pad": "x" * 2048})
            self.assertEqual(stat.S_IMODE(out_dir.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(dest.stat().st_mode), 0o600)
            self.assertEqual(json.loads(dest.read_text(encoding="utf-8"))["ok"], True)

    def test_moonless_dark_sky_evaluates_clear_against_retained_horizon(self):
        import sqlite3
        from avalon.retained_horizons import (
            DEFAULT_HRDEM_SOURCE,
            REQUIRED_VERTICAL_DATUM,
            evaluate_retained_sites_viewing_direction,
        )

        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "ephem"
            cache.mkdir()
            sun_rows = [
                ("2027-Jan-03 22:00", "250.0", "-20.0", "n.a.", "n.a."),
                ("2027-Jan-03 23:00", "265.0", "-30.0", "n.a.", "n.a."),
                ("2027-Jan-04 00:00", "280.0", "-40.0", "n.a.", "n.a."),
                ("2027-Jan-04 01:00", "295.0", "-50.0", "n.a.", "n.a."),
            ]
            # Moon stays well below horizon all night (classic moonless dark-sky night).
            moon_rows = [
                ("2027-Jan-03 22:00", "275.0", "-18.0", "-5.2", "12.0"),
                ("2027-Jan-03 23:00", "285.0", "-28.0", "-5.2", "12.0"),
                ("2027-Jan-04 00:00", "295.0", "-35.0", "-5.2", "12.0"),
                ("2027-Jan-04 01:00", "310.0", "-30.0", "-5.2", "12.0"),
            ]
            for site_id in ("st-johns", "whitbourne"):
                _write_json(
                    cache / f"horizons-sun-{site_id}-20270103-20270104.json",
                    _make_horizons_doc(
                        "sun",
                        site_id,
                        sun_rows,
                        start_hdr="2027-Jan-03 21:00:00.0000",
                        stop_hdr="2027-Jan-04 02:00:00.0000",
                        fetched_utc="2027-01-03T12:00:00Z",
                    ),
                )
                _write_json(
                    cache / f"horizons-moon-{site_id}-20270103-20270104.json",
                    _make_horizons_doc(
                        "moon",
                        site_id,
                        moon_rows,
                        start_hdr="2027-Jan-03 21:00:00.0000",
                        stop_hdr="2027-Jan-04 02:00:00.0000",
                        fetched_utc="2027-01-03T12:00:00Z",
                    ),
                )

            # Synthetic CGVD2013 HRDEM flat terrain cache.
            m4_db = Path(tmp) / "m4-cache.sqlite"
            size = 21
            res_m = 10.0
            half = (size * res_m) / 2.0
            values = [[50.0 for _ in range(size)] for _ in range(size)]
            conn = sqlite3.connect(str(m4_db))
            try:
                conn.execute(
                    "CREATE TABLE objects (source TEXT, key TEXT, valid TEXT, receipt TEXT, expires REAL, payload BLOB)"
                )
                for site_id in ("st-johns", "whitbourne"):
                    payload = {
                        "schemaVersion": 1,
                        "site": site_id,
                        "source": "NRCan HRDEM 1 m DTM",
                        "edition": "synthetic-hrdem-v1",
                        "crs": "EPSG:3979",
                        "datum": REQUIRED_VERTICAL_DATUM,
                        "resolutionMetres": res_m,
                        "units": "m",
                        "width": size,
                        "height": size,
                        "transform": {"x0": -half, "dx": res_m, "rx": 0.0, "y0": half, "ry": 0.0, "dy": -res_m},
                        "values": values,
                        "nodata": -32767.0,
                        "mask": None,
                        "receipt": "2027-01-03T12:00:00Z",
                    }
                    conn.execute(
                        "INSERT INTO objects (source, key, valid, receipt, expires, payload) VALUES (?, ?, ?, ?, ?, ?)",
                        (
                            DEFAULT_HRDEM_SOURCE,
                            json.dumps({"field": site_id, "source": DEFAULT_HRDEM_SOURCE}),
                            "2027-01-03T00:00:00+00:00",
                            "2027-01-03T12:00:00Z",
                            1800000000.0,
                            json.dumps(payload).encode("utf-8"),
                        ),
                    )
                conn.commit()
            finally:
                conn.close()

            index = default_event_index(ephemeris_dir=cache)
            res = index.query(
                EventQuery(
                    start_utc="2027-01-03T20:00:00Z",
                    end_utc="2027-01-04T04:00:00Z",
                    decision_cutoff_utc="2027-01-03T18:00:00Z",
                    as_of_utc="2027-01-03T18:00:00Z",
                )
            )
            dark = next(e for e in res["events"] if e["event_id"] == f"{LOCAL_HORIZONS_PROVIDER_ID}-dark-sky-2027-01-03")
            tracks_by_site = {
                sid: [
                    {"utc": b["valid_utc"], "azimuth_deg": b["azimuth_deg"], "altitude_deg": b["altitude_deg"]}
                    for b in dark["site_visibility"][sid]["bearings"]
                ]
                for sid in ("st-johns", "whitbourne")
            }
            vd, _diags = evaluate_retained_sites_viewing_direction(
                ("st-johns", "whitbourne"),
                decision_cutoff_utc="2027-01-03T18:00:00Z",
                as_of_utc="2027-01-03T18:00:00Z",
                tracks_by_site=tracks_by_site,
                cache_path=m4_db,
                event_id=dark["event_id"],
                target="dark-sky",
                event_interval={"start_utc": dark["valid_start_utc"], "end_utc": dark["valid_end_utc"]},
                access_by_site={
                    "st-johns": {"access_status": "verified_open", "access_disposition": "eligible"},
                    "whitbourne": {"access_status": "unknown", "access_disposition": "unresolved"},
                },
            )
            by_site = {s["site_id"]: s for s in vd["sites"]}
            for sid in ("st-johns", "whitbourne"):
                self.assertEqual(by_site[sid]["overall_status"], "clear")
                moon_track = dark["metadata"]["moon_bearings_by_site"][sid]
                self.assertEqual(len(moon_track), 4)
                self.assertTrue(all(pt["altitude_deg"] < 0.0 for pt in moon_track))
                self.assertEqual(moon_track[0]["altitude_deg"], -18.0)

    def test_single_sample_planet_window_expands_to_cadence_bin_with_provenance(self):
        cases = [
            # Normal pre-dawn Venus: expands forward +3600s.
            (
                "forward",
                "2026-Dec-24 06:00:00.0000",
                "2026-Dec-24 12:00:00.0000",
                "2026-12-24T09:00:00Z",
                "2026-12-24T10:00:00Z",
                3600.0,
            ),
            # Near table end: forward expansion clips to table valid_end_utc.
            (
                "clipped_forward",
                "2026-Dec-24 06:00:00.0000",
                "2026-Dec-24 09:30:00.0000",
                "2026-12-24T09:00:00Z",
                "2026-12-24T09:30:00Z",
                1800.0,
            ),
            # Final sample at table end: falls back backward -3600s.
            (
                "backward_at_end",
                "2026-Dec-24 06:00:00.0000",
                "2026-Dec-24 09:00:00.0000",
                "2026-12-24T08:00:00Z",
                "2026-12-24T09:00:00Z",
                3600.0,
            ),
        ]
        sun_rows = [
            ("2026-Dec-24 08:00", "110.0", "-30.0", "n.a.", "n.a."),
            ("2026-Dec-24 09:00", "120.0", "-22.0", "n.a.", "n.a."),
        ]
        venus_rows = [
            ("2026-Dec-24 08:00", "118.0", "7.5", "-4.5", "65.0"),
            ("2026-Dec-24 09:00", "130.2", "14.7", "-4.5", "65.0"),
        ]
        for label, start_hdr, stop_hdr, exp_start, exp_end, exp_dur in cases:
            with self.subTest(case=label), tempfile.TemporaryDirectory() as tmp:
                cache = Path(tmp)
                for site_id in ("st-johns", "whitbourne"):
                    _write_json(
                        cache / f"horizons-sun-{site_id}-20261224.json",
                        _make_horizons_doc(
                            "sun",
                            site_id,
                            sun_rows,
                            start_hdr=start_hdr,
                            stop_hdr=stop_hdr,
                            fetched_utc="2026-12-23T19:00:00Z",
                        ),
                    )
                    _write_json(
                        cache / f"horizons-venus-{site_id}-20261224.json",
                        _make_horizons_doc(
                            "venus",
                            site_id,
                            venus_rows,
                            start_hdr=start_hdr,
                            stop_hdr=stop_hdr,
                            fetched_utc="2026-12-23T19:00:00Z",
                        ),
                    )
                idx = default_event_index(ephemeris_dir=cache)
                res = idx.query(
                    EventQuery(
                        start_utc="2026-12-24T00:00:00Z",
                        end_utc="2026-12-24T12:00:00Z",
                        decision_cutoff_utc="2026-12-23T20:00:00Z",
                        as_of_utc="2026-12-23T20:00:00Z",
                    )
                )
                venus = next(e for e in res["events"] if e["target_id"] == "venus")
                self.assertEqual(venus["valid_start_utc"], exp_start)
                self.assertEqual(venus["valid_end_utc"], exp_end)
                self.assertTrue(venus["metadata"]["single_sample_cadence_expanded"])
                self.assertEqual(venus["metadata"]["cadence_seconds"], 3600)
                for sid in ("st-johns", "whitbourne"):
                    win = venus["metadata"]["sites"][sid]["windows"][0]
                    self.assertEqual(win["start_utc"], exp_start)
                    self.assertEqual(win["end_utc"], exp_end)
                    self.assertEqual(win["duration_seconds"], exp_dur)
                    self.assertEqual(win["sample_count"], 1)
                    self.assertEqual(win["cadence_seconds"], 3600)
                    self.assertTrue(win["single_sample_cadence_expanded"])
                    # Bearing list keeps only the single observed Horizons sample.
                    self.assertEqual(len(venus["site_visibility"][sid]["bearings"]), 1)
                    self.assertEqual(venus["site_visibility"][sid]["bearings"][0]["valid_utc"], "2026-12-24T09:00:00Z")


if __name__ == "__main__":
    unittest.main()
