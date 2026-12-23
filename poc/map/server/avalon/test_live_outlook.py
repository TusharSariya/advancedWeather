"""Offline unit tests for the read-only 2-week V4 live outlook runner (#895).

All fixtures are synthetic and created inside temporary directories. No test
makes outbound network calls, modifies ``~/.local/state``, or leaks private
coordinates or local filesystem paths.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import struct
import sys
import tempfile
import unittest

from avalon.event_geometry import PUBLIC_SITES
from avalon.live_outlook import (
    OUTLOOK_SCHEMA_VERSION,
    PROBABILITY_CLAIM_STATUS,
    format_outlook_table,
    run_live_outlook,
)
from avalon.local_ephemeris import HORIZONS_TARGETS, LOCAL_HORIZONS_PROVIDER_ID
from avalon.retained_horizons import DEFAULT_HRDEM_SOURCE, REQUIRED_VERTICAL_DATUM
from avalon.v4_cloud_inputs import CLOUD_FIELDS
from avalon.wn3_refresh import (
    MEMBER_COUNT,
    PUBLIC_TOWN_CELLS,
    RETAINED_RIGHTS,
    RETAINED_SCHEMA_USER_VERSION,
)


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload), encoding="utf-8")


def _make_horizons_doc(
    target_id: str,
    site_id: str,
    rows: list[tuple[str, str, str, str, str]],
    *,
    start_hdr: str,
    stop_hdr: str,
    fetched_utc: str,
) -> dict:
    naif_id, label = HORIZONS_TARGETS[target_id]
    site = PUBLIC_SITES[site_id]
    lon_val = site.longitude_deg % 360.0
    alt_km = site.height_m / 1000.0
    lines = [
        f"Target body name: {label} ({naif_id}) {{source: synth_eph_v1}}",
        f"Start time      : A.D. {start_hdr} UT",
        f"Stop  time      : A.D. {stop_hdr} UT",
        "Step-size       : 60 minutes",
        f"Center geodetic : {lon_val:.4f},{site.latitude_deg:.4f},{alt_km:.3f} {{E-lon(deg),Lat(deg),Alt(km)}}",
        "Atmos refraction: NO (AIRLESS)",
        "EOP file        : eop.synth.test",
        "Date__(UT)__HR:MN, , , R.A._(ICRF), DEC_(ICRF), Azi_(a-app), Elev_(a-app), APmag, S-brt, Illu%, delta, deldot, S-O-T,/r, S-T-O,",
        "$$SOE",
    ]
    for ts, az, el, mag, illu in rows:
        lines.append(
            f" {ts}, ,m, 148.99, 13.54, {az}, {el}, {mag}, 5.49, {illu}, 4.70, -22.2, 125.1,/L, 8.6,"
        )
    lines.append("$$EOE")
    return {
        "signature": {"version": "1.2", "source": "NASA/JPL Horizons API"},
        "result": "\n".join(lines),
        "_fetched_utc": fetched_utc,
    }


def _build_synthetic_ephem(ephem_dir: Path, *, fetched_utc: str) -> None:
    ephem_dir.mkdir(parents=True, exist_ok=True)
    # Moonless astronomical darkness on 2027-01-03 night (2027-01-03T22Z .. 2027-01-04T02Z).
    sun_rows = [
        ("2027-Jan-03 22:00", "250.0", "-20.0", "n.a.", "n.a."),
        ("2027-Jan-03 23:00", "265.0", "-30.0", "n.a.", "n.a."),
        ("2027-Jan-04 00:00", "280.0", "-40.0", "n.a.", "n.a."),
        ("2027-Jan-04 01:00", "295.0", "-50.0", "n.a.", "n.a."),
    ]
    # Moon below horizon all night.
    moon_rows = [
        ("2027-Jan-03 22:00", "270.0", "-18.0", "-5.0", "11.0"),
        ("2027-Jan-03 23:00", "280.0", "-25.0", "-5.0", "11.1"),
        ("2027-Jan-04 00:00", "290.0", "-32.0", "-5.0", "11.2"),
        ("2027-Jan-04 01:00", "305.0", "-28.0", "-5.0", "11.3"),
    ]
    # Jupiter high and clear during the same window.
    jupiter_rows = [
        ("2027-Jan-03 22:00", "95.0", "22.0", "-2.4", "99.5"),
        ("2027-Jan-03 23:00", "110.0", "32.0", "-2.4", "99.5"),
        ("2027-Jan-04 00:00", "130.0", "42.0", "-2.4", "99.5"),
        ("2027-Jan-04 01:00", "155.0", "48.0", "-2.4", "99.5"),
    ]
    for site_id in ("st-johns", "whitbourne"):
        for target_id, rows in (("sun", sun_rows), ("moon", moon_rows), ("jupiter", jupiter_rows)):
            _write_json(
                ephem_dir / f"horizons-{target_id}-{site_id}-20270103-20270104.json",
                _make_horizons_doc(
                    target_id,
                    site_id,
                    rows,
                    start_hdr="2027-Jan-03 21:00:00.0000",
                    stop_hdr="2027-Jan-04 03:00:00.0000",
                    fetched_utc=fetched_utc,
                ),
            )


def _build_synthetic_m4_cache(db_path: Path, *, receipt_utc: str, expires_epoch: float) -> None:
    size = 21
    res_m = 10.0
    half = (size * res_m) / 2.0
    values = [[50.0 for _ in range(size)] for _ in range(size)]
    conn = sqlite3.connect(str(db_path))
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
                "receipt": receipt_utc,
            }
            conn.execute(
                "INSERT INTO objects (source, key, valid, receipt, expires, payload) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    DEFAULT_HRDEM_SOURCE,
                    json.dumps({"field": site_id, "source": DEFAULT_HRDEM_SOURCE}),
                    "2027-01-03T00:00:00+00:00",
                    receipt_utc,
                    expires_epoch,
                    json.dumps(payload).encode("utf-8"),
                ),
            )
        conn.commit()
    finally:
        conn.close()


def _build_synthetic_wn3_db(
    db_path: Path,
    *,
    run_utc: str,
    readiness_utc: str,
    receipt_utc: str,
    expires_utc: str,
    revision: str,
    leads: list[int],
    sj_cloud: tuple[float, float, float, float] = (1.0, 0.0, 0.0, 1.0),
    wb_cloud: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0),
) -> None:
    """Create a synthetic retained WN3 SQLite database (user_version=1, mode 0600)."""
    conn = sqlite3.connect(str(db_path))
    try:
        conn.executescript(
            f"""
            CREATE TABLE snapshots (run TEXT, revision TEXT PRIMARY KEY, metadata TEXT);
            CREATE TABLE snapshot_bands (revision TEXT, band TEXT, PRIMARY KEY (revision, band));
            CREATE TABLE bands (id TEXT PRIMARY KEY, receipt TEXT, parents TEXT);
            CREATE TABLE samples (band TEXT, lead INTEGER, field TEXT, payload BLOB, PRIMARY KEY (band, lead, field)) WITHOUT ROWID;
            PRAGMA user_version={RETAINED_SCHEMA_USER_VERSION};
            """
        )
        run_iso = datetime.fromisoformat(run_utc.replace("Z", "+00:00")).isoformat()
        band_id = "b" * 64
        meta = {
            "rights": RETAINED_RIGHTS,
            "readiness": readiness_utc,
            "expires": expires_utc,
            "available_leads": leads,
            "units": {f: "1" for f in CLOUD_FIELDS},
            "cells": [
                {"alias": "st-johns", "id": PUBLIC_TOWN_CELLS["st-johns"]},
                {"alias": "whitbourne", "id": PUBLIC_TOWN_CELLS["whitbourne"]},
            ],
        }
        conn.execute(
            "INSERT INTO snapshots (run, revision, metadata) VALUES (?, ?, ?)",
            (run_iso, revision, json.dumps(meta)),
        )
        conn.execute(
            "INSERT INTO snapshot_bands (revision, band) VALUES (?, ?)",
            (revision, band_id),
        )
        conn.execute(
            "INSERT INTO bands (id, receipt, parents) VALUES (?, ?, ?)",
            (band_id, receipt_utc, json.dumps({})),
        )
        # CLOUD_FIELDS order: total_cloud_cover, low_cloud_cover, medium_cloud_cover, high_cloud_cover
        field_order = ("low_cloud_cover", "medium_cloud_cover", "high_cloud_cover", "total_cloud_cover")
        for lead in leads:
            for idx, field in enumerate(field_order):
                sj_v = float(sj_cloud[idx])
                wb_v = float(wb_cloud[idx])
                # Packed member-major: [m0_sj, m0_wb, m1_sj, m1_wb, ...]
                vals: list[float] = []
                for _m in range(MEMBER_COUNT):
                    vals.append(sj_v)
                    vals.append(wb_v)
                blob = struct.pack(f"<{MEMBER_COUNT * 2}f", *vals)
                conn.execute(
                    "INSERT INTO samples (band, lead, field, payload) VALUES (?, ?, ?, ?)",
                    (band_id, lead, field, blob),
                )
        conn.commit()
    finally:
        conn.close()
    os.chmod(db_path, 0o600)


class LiveOutlookTests(unittest.TestCase):
    def test_end_to_end_offline_strict_vs_open_comparison_and_privacy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            ephem_dir = root / "ephem"
            m4_db = root / "m4-cache.sqlite"
            wn3_db = root / "m5-wn3.sqlite"

            run_utc = "2027-01-03T18:00:00Z"
            readiness_utc = "2027-01-03T19:00:00Z"
            receipt_utc = "2027-01-03T19:30:00Z"
            now_utc = "2027-01-03T20:00:00Z"
            expires_utc = "2027-01-10T18:00:00Z"
            expires_epoch = datetime.fromisoformat(expires_utc.replace("Z", "+00:00")).timestamp()

            _build_synthetic_ephem(ephem_dir, fetched_utc=receipt_utc)
            _build_synthetic_m4_cache(m4_db, receipt_utc=receipt_utc, expires_epoch=expires_epoch)
            # Leads 4..8 cover 2027-01-03T22:00Z .. 2027-01-04T02:00Z.
            _build_synthetic_wn3_db(
                wn3_db,
                run_utc=run_utc,
                readiness_utc=readiness_utc,
                receipt_utc=receipt_utc,
                expires_utc=expires_utc,
                revision="a" * 64,
                leads=[4, 5, 6, 7, 8],
                sj_cloud=(1.0, 0.0, 0.0, 1.0),  # completely overcast at St. John's
                wb_cloud=(0.0, 0.0, 0.0, 0.0),  # crystal clear at Whitbourne
            )
            m4_sha_before = hashlib.sha256(m4_db.read_bytes()).hexdigest()
            wn3_sha_before = hashlib.sha256(wn3_db.read_bytes()).hexdigest()

            guard = {"active": True}

            def _scoped_audit(event: str, args: tuple) -> None:
                if guard["active"] and event in ("socket.connect", "socket.getaddrinfo"):
                    raise AssertionError(f"Unexpected network call: {event} {args}")

            sys.addaudithook(_scoped_audit)
            try:
                strict_res = run_live_outlook(
                    days=14,
                    mode="visual",
                    assume_whitbourne_open=False,
                    now_utc=now_utc,
                    ephemeris_dir=ephem_dir,
                    m4_cache_path=m4_db,
                    wn3_db_path=wn3_db,
                )
                assumed_res = run_live_outlook(
                    days=14,
                    mode="visual",
                    assume_whitbourne_open=True,
                    now_utc=now_utc,
                    ephemeris_dir=ephem_dir,
                    m4_cache_path=m4_db,
                    wn3_db_path=wn3_db,
                )
            finally:
                guard["active"] = False

            # DB files untouched, zero WAL/SHM sidecars.
            self.assertEqual(hashlib.sha256(m4_db.read_bytes()).hexdigest(), m4_sha_before)
            self.assertEqual(hashlib.sha256(wn3_db.read_bytes()).hexdigest(), wn3_sha_before)
            self.assertFalse((root / "m4-cache.sqlite-wal").exists())
            self.assertFalse((root / "m5-wn3.sqlite-wal").exists())

            self.assertEqual(strict_res["schema_version"], OUTLOOK_SCHEMA_VERSION)
            self.assertEqual(strict_res["probability_claim_status"], PROBABILITY_CLAIM_STATUS)
            self.assertEqual(strict_res["network_fetches"], 0)
            self.assertTrue(strict_res["read_only"])
            self.assertEqual(strict_res["display_timezone"], "America/St_Johns")
            self.assertFalse(strict_res["include_simulations"])

            # Every returned event is non-simulation.
            self.assertTrue(all(ev["evidence_kind"] != "simulation" for ev in strict_res["events"]))

            by_id = {ev["event_id"]: ev for ev in strict_res["events"]}
            dark_id = f"{LOCAL_HORIZONS_PROVIDER_ID}-dark-sky-2027-01-03"
            jup_id = f"{LOCAL_HORIZONS_PROVIDER_ID}-jupiter-2027-01-03"
            self.assertIn(dark_id, by_id)
            self.assertIn(jup_id, by_id)

            # Moonless dark-sky night evaluates clear (NOT obstructed) at both sites!
            dark = by_id[dark_id]
            self.assertEqual(dark["horizon"]["st-johns"]["overall_status"], "clear")
            self.assertEqual(dark["horizon"]["whitbourne"]["overall_status"], "clear")
            self.assertEqual(dark["horizon"]["st-johns"]["access_status"], "verified_open")
            self.assertEqual(dark["horizon"]["whitbourne"]["access_status"], "unknown")
            self.assertTrue(dark["wn3_overlap"])

            # Strict ADR 0002 separation: Whitbourne unknown access -> abstain.
            strict_dec = dark["strict_live_decision"]
            self.assertEqual(strict_dec["action"], "abstain")
            self.assertIsNone(strict_dec["winner_site_id"])
            self.assertFalse(strict_dec["conditional_on_site_access"])
            self.assertEqual(strict_dec["whitbourne_access_status"], "unknown")
            self.assertEqual(strict_dec["probability_claim_status"], PROBABILITY_CLAIM_STATUS)

            # Weather+Horizon comparison (conditional on open access): Whitbourne wins clearly.
            comp = dark["weather_horizon_comparison"]
            self.assertTrue(comp["conditional_on_site_access"])
            self.assertEqual(comp["whitbourne_access_status"], "verified_open")
            self.assertEqual(comp["probability_claim_status"], PROBABILITY_CLAIM_STATUS)
            self.assertEqual(comp["action"], "drive")
            self.assertEqual(comp["winner_site_id"], "whitbourne")
            self.assertIsNotNone(comp["drive_vs_home_utility_margin"])
            self.assertGreater(comp["drive_vs_home_utility_margin"][0], 0.0)
            self.assertEqual(comp["site_masses"]["st-johns"]["fail_mass"], 1.0)
            self.assertEqual(comp["site_masses"]["whitbourne"]["pass_mass"], 1.0)
            self.assertFalse(comp["wn3_coverage"]["renormalization_applied"])

            # Explicit --assume-whitbourne-open promotes strict decision to conditional drive.
            assumed_dark = next(e for e in assumed_res["events"] if e["event_id"] == dark_id)
            self.assertEqual(assumed_dark["strict_live_decision"]["action"], "drive")
            self.assertEqual(assumed_dark["strict_live_decision"]["winner_site_id"], "whitbourne")
            self.assertTrue(assumed_dark["strict_live_decision"]["conditional_on_site_access"])

            # Table renders cleanly in NST/NDT.
            table = format_outlook_table(strict_res)
            self.assertIn("NST", table)
            self.assertIn("uncalibrated-withheld", table)
            self.assertIn("abstain", table)
            self.assertIn("whitbourne", table)

            # Privacy: zero coordinates, zero filesystem paths, zero DB filenames.
            serialized = json.dumps(strict_res) + "\n" + table
            for forbidden in (
                str(root),
                str(Path.home()),
                "m5-wn3.sqlite",
                "m4-cache.sqlite",
                '"latitude"',
                '"longitude"',
                '"lat"',
                '"lon"',
                '"coordinates"',
            ):
                self.assertNotIn(forbidden, serialized)

    def test_missing_stores_degrade_cleanly_and_disclose_simulations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            # Bundled simulation fixtures exist inside the December 2026 window.
            res = run_live_outlook(
                days=5,
                mode="visual",
                now_utc="2026-12-22T20:00:00Z",
                ephemeris_dir=root / "absent-ephem",
                m4_cache_path=root / "absent-m4.sqlite",
                wn3_db_path=root / "absent-wn3.sqlite",
            )
            self.assertEqual(res["wn3_gap_reason"], "wn3_store_unavailable")
            self.assertIsNone(res["wn3_snapshot"])
            self.assertGreaterEqual(res["simulation_events_detected_count"], 1)
            self.assertEqual(
                res["simulation_events_excluded_count"],
                res["simulation_events_detected_count"],
            )
            self.assertTrue(all(ev["evidence_kind"] != "simulation" for ev in res["events"]))
            serialized = json.dumps(res)
            self.assertNotIn(str(root), serialized)
            self.assertNotIn("absent-wn3.sqlite", serialized)

    def test_invalid_arguments_raise_value_error(self) -> None:
        with self.assertRaises(ValueError):
            run_live_outlook(days=0)
        with self.assertRaises(ValueError):
            run_live_outlook(days=14, mode="invalid-mode")

    def test_viewing_direction_status_normalization(self) -> None:
        from avalon.live_outlook import _build_event_visibility_for_v4, _normalize_v4_viewing_status

        self.assertEqual(_normalize_v4_viewing_status("clear"), "clear")
        self.assertEqual(_normalize_v4_viewing_status("partial_clear"), "clear")
        self.assertEqual(_normalize_v4_viewing_status("partial"), "clear")
        self.assertEqual(_normalize_v4_viewing_status("obstructed"), "obstructed")
        self.assertEqual(_normalize_v4_viewing_status("partial_obstructed"), "obstructed")
        self.assertEqual(_normalize_v4_viewing_status("unknown"), "unknown")

        ev_vis = _build_event_visibility_for_v4(
            {"event_id": "evt-p", "category": "planets", "evidence_kind": "retained"},
            {
                "st-johns": {
                    "overall_status": "partial_clear",
                    "segments": [{"start_utc": "2027-01-03T22:00:00Z", "end_utc": "2027-01-03T23:00:00Z", "status": "clear"}],
                },
                "whitbourne": {"overall_status": "partial_obstructed", "segments": []},
            },
        )
        self.assertEqual(ev_vis["sites"]["st-johns"]["status"], "partial")
        self.assertEqual(len(ev_vis["sites"]["st-johns"]["intervals"]), 1)
        self.assertEqual(ev_vis["sites"]["whitbourne"]["status"], "unavailable")

    def test_single_sample_venus_evaluates_end_to_end_with_nonzero_window(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            ephem_dir = root / "ephem"
            ephem_dir.mkdir(parents=True, exist_ok=True)
            m4_db = root / "m4-cache.sqlite"
            wn3_db = root / "m5-wn3.sqlite"

            run_utc = "2027-01-04T06:00:00Z"
            readiness_utc = "2027-01-04T07:00:00Z"
            receipt_utc = "2027-01-04T07:30:00Z"
            now_utc = "2027-01-04T08:00:00Z"
            expires_utc = "2027-01-10T18:00:00Z"
            expires_epoch = datetime.fromisoformat(expires_utc.replace("Z", "+00:00")).timestamp()

            # Only 09:00Z satisfies Sun <= -18 deg and Venus >= 10 deg.
            sun_rows = [
                ("2027-Jan-04 08:00", "110.0", "-30.0", "n.a.", "n.a."),
                ("2027-Jan-04 09:00", "120.0", "-22.0", "n.a.", "n.a."),
                ("2027-Jan-04 10:00", "130.0", "-12.3", "n.a.", "n.a."),
            ]
            venus_rows = [
                ("2027-Jan-04 08:00", "118.0", "7.5", "-4.5", "65.0"),
                ("2027-Jan-04 09:00", "130.2", "14.7", "-4.5", "65.0"),
                ("2027-Jan-04 10:00", "143.8", "21.6", "-4.5", "65.0"),
            ]
            for site_id in ("st-johns", "whitbourne"):
                _write_json(
                    ephem_dir / f"horizons-sun-{site_id}-20270104.json",
                    _make_horizons_doc(
                        "sun",
                        site_id,
                        sun_rows,
                        start_hdr="2027-Jan-04 06:00:00.0000",
                        stop_hdr="2027-Jan-04 12:00:00.0000",
                        fetched_utc=receipt_utc,
                    ),
                )
                _write_json(
                    ephem_dir / f"horizons-venus-{site_id}-20270104.json",
                    _make_horizons_doc(
                        "venus",
                        site_id,
                        venus_rows,
                        start_hdr="2027-Jan-04 06:00:00.0000",
                        stop_hdr="2027-Jan-04 12:00:00.0000",
                        fetched_utc=receipt_utc,
                    ),
                )
            _build_synthetic_m4_cache(m4_db, receipt_utc=receipt_utc, expires_epoch=expires_epoch)
            # Lead 3 (09:00Z): St. John's overcast, Whitbourne clear.
            # Lead 4 (10:00Z): omitted from the 1h expanded Venus frame evaluation.
            _build_synthetic_wn3_db(
                wn3_db,
                run_utc=run_utc,
                readiness_utc=readiness_utc,
                receipt_utc=receipt_utc,
                expires_utc=expires_utc,
                revision="c" * 64,
                leads=[3, 4],
                sj_cloud=(1.0, 0.0, 0.0, 1.0),
                wb_cloud=(0.0, 0.0, 0.0, 0.0),
            )

            res = run_live_outlook(
                days=2,
                mode="visual",
                assume_whitbourne_open=False,
                now_utc=now_utc,
                ephemeris_dir=ephem_dir,
                m4_cache_path=m4_db,
                wn3_db_path=wn3_db,
            )
            venus_id = f"{LOCAL_HORIZONS_PROVIDER_ID}-venus-2027-01-03"
            venus = next(e for e in res["events"] if e["event_id"] == venus_id)

            self.assertEqual(venus["valid_start_utc"], "2027-01-04T09:00:00Z")
            self.assertEqual(venus["valid_end_utc"], "2027-01-04T10:00:00Z")
            self.assertEqual(venus["wn3_window"]["start_utc"], "2027-01-04T09:00:00Z")
            self.assertEqual(venus["wn3_window"]["end_utc"], "2027-01-04T10:00:00Z")
            self.assertEqual(venus["wn3_window"]["hour_count"], 1)
            self.assertEqual(venus["horizon"]["st-johns"]["overall_status"], "clear")
            self.assertEqual(venus["horizon"]["whitbourne"]["overall_status"], "clear")

            self.assertEqual(venus["strict_live_decision"]["action"], "abstain")
            comp = venus["weather_horizon_comparison"]
            self.assertEqual(comp["action"], "drive")
            self.assertEqual(comp["winner_site_id"], "whitbourne")
            self.assertIsNotNone(comp["drive_vs_home_utility_margin"])
            self.assertGreater(comp["drive_vs_home_utility_margin"][0], 0.0)
            self.assertEqual(comp["site_masses"]["st-johns"]["fail_mass"], 1.0)
            self.assertEqual(comp["site_masses"]["whitbourne"]["pass_mass"], 1.0)

            table = format_outlook_table(res)
            self.assertIn("05:30-06:30 NST", table)
            venus_line = next(line for line in table.splitlines() if "venus-2027-01-03" in line)
            self.assertNotIn("n/a", venus_line)


if __name__ == "__main__":
    unittest.main()
