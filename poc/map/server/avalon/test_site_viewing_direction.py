"""Regression tests for M6.4.3 per-site viewing direction evaluator and route."""

from __future__ import annotations

from copy import deepcopy
import unittest

from fastapi.testclient import TestClient

from poc.map.server.app import create_app
from poc.map.server.avalon.event_index import SkyPoint
from poc.map.server.avalon.site_shortlist import (
    DEFAULT_REPLAY_CUTOFF_UTC,
    build_site_shortlist,
)
from poc.map.server.avalon.site_viewing_direction import (
    PROBABILITY_CLAIM_STATUS,
    REQUIRED_VERTICAL_DATUM,
    SCHEMA_VERSION,
    ViewingDirectionError,
    evaluate_sites_viewing_direction,
)


def _fresh_terrain(
    *,
    site_id: str = "whitbourne",
    sectors: list[dict],
    source: str = "synthetic-hrdem",
    product: str = "HRDEM",
    resolution_m: float = 1.0,
    sector_width_deg: float = 2.0,
    vertical_datum: str = REQUIRED_VERTICAL_DATUM,
    evidence_kind: str = "simulation",
    release_utc: str = "2026-12-23T18:00:00Z",
    received_utc: str | None = "2026-12-23T18:30:00Z",
    expires_utc: str | None = "2026-12-24T12:00:00Z",
    complete: bool = True,
) -> dict:
    return {
        "site_id": site_id,
        "source": source,
        "edition": "synthetic-v1",
        "product": product,
        "resolution_m": resolution_m,
        "sector_width_deg": sector_width_deg,
        "vertical_datum": vertical_datum,
        "evidence_kind": evidence_kind,
        "release_utc": release_utc,
        "received_utc": received_utc,
        "expires_utc": expires_utc,
        "complete": complete,
        "sectors": sectors,
    }


def _fresh_buildings(
    *,
    site_id: str = "whitbourne",
    obstacles: list[dict],
    vertical_datum: str = REQUIRED_VERTICAL_DATUM,
    covered: bool = True,
    release_utc: str = "2026-12-23T18:00:00Z",
    received_utc: str | None = "2026-12-23T18:30:00Z",
    expires_utc: str | None = "2026-12-24T12:00:00Z",
    evidence_kind: str = "simulation",
) -> dict:
    return {
        "site_id": site_id,
        "source": "synthetic-footprints",
        "edition": "synthetic-v1",
        "vertical_datum": vertical_datum,
        "evidence_kind": evidence_kind,
        "release_utc": release_utc,
        "received_utc": received_utc,
        "expires_utc": expires_utc,
        "covered": covered,
        "obstacles": obstacles,
    }


def _fresh_lighting(
    *,
    site_id: str = "whitbourne",
    sectors: list[dict],
    source: str = "synthetic-viirs",
    product: str = "daily",
    release_utc: str = "2026-12-23T18:00:00Z",
    received_utc: str | None = "2026-12-23T18:30:00Z",
    expires_utc: str | None = "2026-12-24T12:00:00Z",
    evidence_kind: str = "simulation",
) -> dict:
    return {
        "site_id": site_id,
        "source": source,
        "edition": "synthetic-v1",
        "product": product,
        "units": "nW cm^-2 sr^-1",
        "date": "2026-12-22",
        "evidence_kind": evidence_kind,
        "release_utc": release_utc,
        "received_utc": received_utc,
        "expires_utc": expires_utc,
        "sectors": sectors,
    }


class SiteViewingDirectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cutoff = DEFAULT_REPLAY_CUTOFF_UTC  # 2026-12-23T21:00:00Z (17:30 NST)

    def test_ridge_removes_only_obstructed_intervals_and_preserves_resolution(self) -> None:
        # Track sweeps east from 80° -> 100° over 60 minutes (1° every 3 minutes) at constant 12° alt.
        # Terrain ridge blocks ONLY 88°..94° (18° elev vs 12° target); 80°..88° and 94°..100° are 2° (clear).
        terrain = _fresh_terrain(
            sector_width_deg=2.0,
            sectors=[
                {"azimuth_min_deg": 80.0, "azimuth_max_deg": 88.0, "elevation_deg": 2.0, "margin_deg": 0.5},
                {"azimuth_min_deg": 88.0, "azimuth_max_deg": 94.0, "elevation_deg": 18.0, "margin_deg": 0.5},
                {"azimuth_min_deg": 94.0, "azimuth_max_deg": 100.0, "elevation_deg": 2.0, "margin_deg": 0.5},
            ],
        )
        buildings = _fresh_buildings(obstacles=[])
        lighting = _fresh_lighting(
            sectors=[
                {"azimuth_min_deg": 80.0, "azimuth_max_deg": 100.0, "radiance": 1.2, "local_glare": "none", "snow_flag": "snow_free", "lunar_flag": "none"},
            ]
        )
        payload = {
            "decision_cutoff_utc": self.cutoff,
            "event_id": "synthetic-ridge-sweep",
            "target": "jupiter",
            "evidence_kind": "simulation",
            "sites": [
                {
                    "site_id": "whitbourne",
                    "label": "Whitbourne",
                    "access_status": "unknown",
                    "track": [
                        {"utc": "2026-12-23T22:00:00Z", "azimuth_deg": 80.0, "altitude_deg": 12.0},
                        {"utc": "2026-12-23T23:00:00Z", "azimuth_deg": 100.0, "altitude_deg": 12.0},
                    ],
                    "terrain": terrain,
                    "buildings": buildings,
                    "lighting": lighting,
                }
            ],
        }
        snapshot = deepcopy(payload)
        res = evaluate_sites_viewing_direction(payload)
        self.assertEqual(payload, snapshot)  # Never mutates input.

        self.assertEqual(res["schema_version"], SCHEMA_VERSION)
        self.assertEqual(res["display_timezone"], "America/St_Johns")
        self.assertEqual(res["probability_claim_status"], PROBABILITY_CLAIM_STATUS)
        self.assertFalse(res["silent_fallback_permitted"])
        self.assertTrue(res["has_simulation"])

        site = res["sites"][0]
        self.assertEqual(site["overall_status"], "partial_clear")
        self.assertEqual(site["angular_resolution"]["terrain_sector_width_deg"], 2.0)
        self.assertEqual(site["angular_resolution"]["terrain_resolution_m"], 1.0)
        self.assertEqual(site["angular_resolution"]["terrain_vertical_datum"], REQUIRED_VERTICAL_DATUM)

        segs = site["segments"]
        self.assertEqual([s["status"] for s in segs], ["clear", "obstructed", "clear"])
        self.assertIsNone(segs[0]["cause"])
        self.assertEqual(segs[1]["cause"], "terrain_ridge")
        self.assertIsNone(segs[2]["cause"])

        # Exact split timestamps: 80->88 is 8/20 * 60m = 24m; 88->94 is 18m; 94->100 is 18m.
        self.assertEqual(segs[0]["start_utc"], "2026-12-23T22:00:00Z")
        self.assertEqual(segs[0]["end_utc"], "2026-12-23T22:24:00Z")
        self.assertEqual(segs[0]["start_local"]["iso"], "2026-12-23T18:30:00-03:30")
        self.assertEqual(segs[0]["end_local"]["iso"], "2026-12-23T18:54:00-03:30")
        self.assertEqual(segs[1]["start_utc"], "2026-12-23T22:24:00Z")
        self.assertEqual(segs[1]["end_utc"], "2026-12-23T22:42:00Z")
        self.assertEqual(segs[2]["start_utc"], "2026-12-23T22:42:00Z")
        self.assertEqual(segs[2]["end_utc"], "2026-12-23T23:00:00Z")

        self.assertEqual(site["duration_totals_seconds"]["clear"], 2520.0)
        self.assertEqual(site["duration_totals_seconds"]["obstructed"], 1080.0)
        self.assertEqual(site["duration_totals_seconds"]["unknown"], 0.0)
        self.assertEqual(site["duration_totals_seconds"]["total"], 3600.0)
        self.assertEqual(len(site["clear_intervals"]), 2)
        self.assertEqual(len(site["obstructed_intervals"]), 1)

        # All coverage flags explicitly True and scattered skyglow remains unknown (never zeroed by ridge).
        for seg in segs:
            self.assertTrue(seg["coverage"]["terrain_covered"])
            self.assertTrue(seg["coverage"]["buildings_covered"])
            self.assertTrue(seg["coverage"]["lighting_covered"])
            self.assertEqual(seg["lighting"]["scattered_skyglow"], "unknown")

        # Deterministic revision across repeated calls.
        res2 = evaluate_sites_viewing_direction(payload)
        self.assertEqual(res["evaluation_revision"], res2["evaluation_revision"])

    def test_altitude_crossing_ridge_splits_start_obstructed_then_clear(self) -> None:
        # Constant ridge at 10° (+0.5° margin => 10.5° upper bound). Target rises from 6.5° to 14.5° over 40m.
        # Crossing at 10.5° occurs at fraction 4/8 = 0.5 (20m mark).
        payload = {
            "decision_cutoff_utc": self.cutoff,
            "evidence_kind": "simulation",
            "sites": [
                {
                    "site_id": "whitbourne",
                    "track": [
                        {"utc": "2026-12-23T22:00:00Z", "azimuth_deg": 90.0, "altitude_deg": 6.5},
                        {"utc": "2026-12-23T22:40:00Z", "azimuth_deg": 90.0, "altitude_deg": 14.5},
                    ],
                    "terrain": _fresh_terrain(
                        sectors=[{"azimuth_min_deg": 85.0, "azimuth_max_deg": 95.0, "elevation_deg": 10.0, "margin_deg": 0.5}]
                    ),
                }
            ],
        }
        site = evaluate_sites_viewing_direction(payload)["sites"][0]
        segs = site["segments"]
        self.assertEqual([s["status"] for s in segs], ["obstructed", "clear"])
        self.assertEqual(segs[0]["cause"], "terrain_ridge")
        self.assertEqual(segs[0]["end_utc"], "2026-12-23T22:20:00Z")
        self.assertEqual(segs[1]["start_utc"], "2026-12-23T22:20:00Z")
        self.assertEqual(segs[0]["duration_seconds"], 1200.0)
        self.assertEqual(segs[1]["duration_seconds"], 1200.0)
        # Missing buildings layer explicitly flagged without hiding terrain obstruction.
        self.assertFalse(segs[1]["coverage"]["buildings_covered"])
        self.assertIn("missing_building_coverage", segs[1]["gaps"])

    def test_missing_or_masked_terrain_cannot_certify_clearance_even_at_high_altitude(self) -> None:
        # Case A: missing sector in azimuth range; Case B: masked sector; Case C: terrain completely None.
        cases = [
            (
                "missing_sector",
                _fresh_terrain(
                    sectors=[{"azimuth_min_deg": 0.0, "azimuth_max_deg": 40.0, "elevation_deg": 1.0}]
                ),
                "missing_terrain_coverage",
            ),
            (
                "masked_sector",
                _fresh_terrain(
                    sectors=[
                        {
                            "azimuth_min_deg": 170.0,
                            "azimuth_max_deg": 190.0,
                            "elevation_deg": None,
                            "masked": True,
                        }
                    ]
                ),
                "masked_terrain_sector",
            ),
            ("absent_terrain", None, "missing_terrain_coverage"),
            (
                "site_mismatch_terrain",
                _fresh_terrain(
                    site_id="st-johns",
                    sectors=[{"azimuth_min_deg": 0.0, "azimuth_max_deg": 360.0, "elevation_deg": 0.0}],
                ),
                "terrain_site_mismatch",
            ),
        ]
        for label, terrain, expected_gap in cases:
            with self.subTest(label=label):
                res = evaluate_sites_viewing_direction(
                    {
                        "decision_cutoff_utc": self.cutoff,
                        "evidence_kind": "simulation",
                        "sites": [
                            {
                                "site_id": "whitbourne",
                                "track": [
                                    {"utc": "2026-12-23T22:00:00Z", "azimuth_deg": 180.0, "altitude_deg": 75.0},
                                    {"utc": "2026-12-23T22:30:00Z", "azimuth_deg": 180.0, "altitude_deg": 78.0},
                                ],
                                "terrain": terrain,
                            }
                        ],
                    }
                )
                site = res["sites"][0]
                self.assertEqual(site["overall_status"], "unknown")
                self.assertEqual(site["clear_intervals"], [])
                self.assertEqual(len(site["unknown_intervals"]), 1)
                self.assertIn(expected_gap, site["unknown_intervals"][0]["gaps"])
                self.assertFalse(site["unknown_intervals"][0]["coverage"]["terrain_covered"])

    def test_darkness_never_proves_or_overrides_access_status(self) -> None:
        # Build real shortlist output for St. John's (unknown) and a closed site (excluded).
        shortlist = build_site_shortlist(
            {
                "decision_cutoff_utc": self.cutoff,
                "visit": {
                    "arrival_utc": "2026-12-23T22:00:00Z",
                    "packup_end_utc": "2026-12-23T23:30:00Z",
                },
                "custom_candidates": [
                    {
                        "site_id": "closed-dark-park",
                        "label": "Closed Dark Park",
                        "opening_hours": [
                            {
                                "id": "day-only",
                                "source_id": "park-notice",
                                "released_at": "2026-12-23T18:00:00Z",
                                "received_at": "2026-12-23T18:10:00Z",
                                "valid_from": "2026-12-23T00:00:00Z",
                                "valid_through": "2026-12-24T23:59:59Z",
                                "expires_at": "2026-12-24T23:59:59Z",
                                "rules": [{"days": "all", "open_local": "08:00", "close_local": "17:00"}],
                            }
                        ],
                    }
                ],
            }
        )
        by_id = {e["site_id"]: e for bucket in ("eligible", "excluded", "unresolved") for e in shortlist[bucket]}
        self.assertEqual(by_id["st-johns"]["access_status"], "unknown")
        self.assertEqual(by_id["closed-dark-park"]["access_status"], "closed")
        self.assertEqual(by_id["closed-dark-park"]["disposition"], "excluded")

        dark_lighting = lambda sid: _fresh_lighting(
            site_id=sid,
            sectors=[
                {
                    "azimuth_min_deg": 0.0,
                    "azimuth_max_deg": 360.0,
                    "radiance": 0.0,
                    "glare_class": "dark",
                    "local_glare": "none",
                    "snow_flag": "snow_free",
                    "lunar_flag": "none",
                }
            ],
        )
        clear_terrain = lambda sid: _fresh_terrain(
            site_id=sid,
            sectors=[{"azimuth_min_deg": 0.0, "azimuth_max_deg": 360.0, "elevation_deg": 0.0}],
        )
        res = evaluate_sites_viewing_direction(
            {
                "decision_cutoff_utc": self.cutoff,
                "evidence_kind": "simulation",
                "sites": [
                    {
                        "site_id": "st-johns",
                        "label": by_id["st-johns"]["label"],
                        "access_status": by_id["st-johns"]["access_status"],
                        "access_disposition": by_id["st-johns"]["disposition"],
                        "access_reasons": by_id["st-johns"]["reasons"],
                        "track": [
                            {"utc": "2026-12-23T22:00:00Z", "azimuth_deg": 180.0, "altitude_deg": 30.0},
                            {"utc": "2026-12-23T22:30:00Z", "azimuth_deg": 185.0, "altitude_deg": 32.0},
                        ],
                        "terrain": clear_terrain("st-johns"),
                        "lighting": dark_lighting("st-johns"),
                    },
                    {
                        "site_id": "closed-dark-park",
                        "label": by_id["closed-dark-park"]["label"],
                        "access_status": by_id["closed-dark-park"]["access_status"],
                        "access_disposition": by_id["closed-dark-park"]["disposition"],
                        "access_reasons": by_id["closed-dark-park"]["reasons"],
                        "track": [
                            {"utc": "2026-12-23T22:00:00Z", "azimuth_deg": 180.0, "altitude_deg": 30.0},
                            {"utc": "2026-12-23T22:30:00Z", "azimuth_deg": 185.0, "altitude_deg": 32.0},
                        ],
                        "terrain": clear_terrain("closed-dark-park"),
                        "lighting": dark_lighting("closed-dark-park"),
                    },
                ],
            }
        )
        sites = {s["site_id"]: s for s in res["sites"]}
        # Both sites have crystal-clear sky & radiance=0.0 dark rating, yet access stays STRICTLY unchanged!
        self.assertEqual(sites["st-johns"]["overall_status"], "clear")
        self.assertEqual(sites["st-johns"]["segments"][0]["lighting"]["glare_class"], "dark")
        self.assertEqual(sites["st-johns"]["access_status"], "unknown")
        self.assertEqual(sites["st-johns"]["access_disposition"], "unresolved")
        self.assertTrue(sites["st-johns"]["darkness_cannot_prove_access"])

        self.assertEqual(sites["closed-dark-park"]["overall_status"], "clear")
        self.assertEqual(sites["closed-dark-park"]["segments"][0]["lighting"]["glare_class"], "dark")
        self.assertEqual(sites["closed-dark-park"]["access_status"], "closed")
        self.assertEqual(sites["closed-dark-park"]["access_disposition"], "excluded")
        self.assertIn("closed_at_arrival", sites["closed-dark-park"]["access_reasons"])
        self.assertTrue(sites["closed-dark-park"]["darkness_cannot_prove_access"])

    def test_building_obstruction_and_combined_effective_elevation(self) -> None:
        # Flat terrain at 2°, building spans 120°..130° at 16° elev. Track sweeps 110°..140° at 10° alt.
        terrain = _fresh_terrain(
            sectors=[{"azimuth_min_deg": 100.0, "azimuth_max_deg": 150.0, "elevation_deg": 2.0}]
        )
        buildings = _fresh_buildings(
            obstacles=[
                {
                    "obstacle_id": "harbour-warehouse",
                    "kind": "building",
                    "azimuth_min_deg": 120.0,
                    "azimuth_max_deg": 130.0,
                    "elevation_deg": 16.0,
                    "margin_deg": 0.5,
                    "height_m": 28.0,
                    "distance_m": 97.0,
                }
            ]
        )
        res = evaluate_sites_viewing_direction(
            {
                "decision_cutoff_utc": self.cutoff,
                "evidence_kind": "simulation",
                "sites": [
                    {
                        "site_id": "whitbourne",
                        "track": [
                            {"utc": "2026-12-23T22:00:00Z", "azimuth_deg": 110.0, "altitude_deg": 10.0},
                            {"utc": "2026-12-23T22:30:00Z", "azimuth_deg": 140.0, "altitude_deg": 10.0},
                        ],
                        "terrain": terrain,
                        "buildings": buildings,
                    }
                ],
            }
        )
        site = res["sites"][0]
        segs = site["segments"]
        self.assertEqual([s["status"] for s in segs], ["clear", "obstructed", "clear"])
        self.assertEqual(segs[1]["cause"], "building_obstacle")
        self.assertEqual(segs[1]["controlling_source"], "building_obstacle:harbour-warehouse")
        self.assertEqual(segs[1]["start_utc"], "2026-12-23T22:10:00Z")
        self.assertEqual(segs[1]["end_utc"], "2026-12-23T22:20:00Z")
        self.assertEqual(segs[1]["terrain_elevation_deg"], 2.0)
        self.assertEqual(segs[1]["building_elevation_deg"], 16.0)
        self.assertEqual(segs[1]["effective_obstruction_deg"], 16.0)
        self.assertEqual(segs[1]["effective_upper_deg"], 16.5)

        bldg_sector = [s for s in site["sector_profile"] if s["azimuth_min_deg"] == 120.0][0]
        self.assertEqual(bldg_sector["effective_obstruction_deg"], 16.0)
        self.assertTrue(bldg_sector["terrain_covered"])
        self.assertTrue(bldg_sector["buildings_covered"])

    def test_wraparound_north_sector_and_midnight_crossing(self) -> None:
        # Positive upcoming event date (2027-01-10 UTC crossing local midnight in America/St_Johns).
        # Track sweeps across north 355° -> 5° (10° total over 20 min => 0.5°/min).
        # North-wrapping ridge spans 358°..2° (4° wide => 8 min from 03:26Z to 03:34Z).
        cutoff = "2027-01-10T01:00:00Z"
        pt0 = SkyPoint(valid_utc="2027-01-10T03:20:00Z", azimuth_deg=355.0, altitude_deg=15.0)
        pt1 = SkyPoint(valid_utc="2027-01-10T03:40:00Z", azimuth_deg=5.0, altitude_deg=15.0)
        terrain = _fresh_terrain(
            release_utc="2027-01-09T20:00:00Z",
            received_utc="2027-01-09T20:15:00Z",
            expires_utc="2027-01-11T00:00:00Z",
            sectors=[
                {"azimuth_min_deg": 350.0, "azimuth_max_deg": 358.0, "elevation_deg": 2.0},
                {"azimuth_min_deg": 358.0, "azimuth_max_deg": 2.0, "elevation_deg": 20.0},
                {"azimuth_min_deg": 2.0, "azimuth_max_deg": 10.0, "elevation_deg": 2.0},
            ],
        )
        lighting = _fresh_lighting(
            release_utc="2027-01-09T20:00:00Z",
            received_utc="2027-01-09T20:15:00Z",
            expires_utc="2027-01-11T00:00:00Z",
            sectors=[
                {"azimuth_min_deg": 355.0, "azimuth_max_deg": 5.0, "radiance": 0.4, "snow_flag": "snow_free"},
            ],
        )
        res = evaluate_sites_viewing_direction(
            {
                "decision_cutoff_utc": cutoff,
                "target": "aurora-arc",
                "evidence_kind": "simulation",
                "sites": [
                    {
                        "site_id": "whitbourne",
                        "track": [
                            {"valid_utc": pt0.valid_utc, "azimuth_deg": pt0.azimuth_deg, "altitude_deg": pt0.altitude_deg},
                            {"valid_utc": pt1.valid_utc, "azimuth_deg": pt1.azimuth_deg, "altitude_deg": pt1.altitude_deg},
                        ],
                        "terrain": terrain,
                        "lighting": lighting,
                    }
                ],
            }
        )
        site = res["sites"][0]
        segs = site["segments"]
        self.assertEqual([s["status"] for s in segs], ["clear", "obstructed", "clear"])
        self.assertEqual(segs[0]["end_utc"], "2027-01-10T03:26:00Z")
        self.assertEqual(segs[1]["start_utc"], "2027-01-10T03:26:00Z")
        self.assertEqual(segs[1]["end_utc"], "2027-01-10T03:34:00Z")
        self.assertEqual(segs[1]["cause"], "terrain_ridge")
        self.assertEqual(segs[1]["compass_start"], "N")
        self.assertEqual(segs[1]["compass_end"], "N")
        # 2027-01-10T03:20Z is 2027-01-09T23:50-03:30; 03:40Z is 2027-01-10T00:10-03:30 (midnight crossed!).
        self.assertEqual(segs[0]["start_local"]["local_date"], "2027-01-09")
        self.assertTrue(segs[1]["crosses_local_midnight"])
        self.assertEqual(segs[2]["end_local"]["local_date"], "2027-01-10")
        self.assertEqual(segs[1]["lighting"]["glare_class"], "dark")

    def test_datum_mismatch_stale_expired_and_late_cutoff_negatives(self) -> None:
        base_track = [
            {"utc": "2026-12-23T22:00:00Z", "azimuth_deg": 90.0, "altitude_deg": 40.0},
            {"utc": "2026-12-23T22:30:00Z", "azimuth_deg": 95.0, "altitude_deg": 40.0},
        ]
        # 1. Terrain vertical datum mismatch
        r_datum = evaluate_sites_viewing_direction(
            {
                "decision_cutoff_utc": self.cutoff,
                "evidence_kind": "provider",
                "sites": [
                    {
                        "site_id": "st-johns",
                        "track": base_track,
                        "terrain": _fresh_terrain(
                            site_id="st-johns",
                            vertical_datum="CGVD28",
                            evidence_kind="provider",
                            sectors=[{"azimuth_min_deg": 0.0, "azimuth_max_deg": 360.0, "elevation_deg": 0.0}],
                        ),
                    }
                ],
            }
        )
        self.assertEqual(r_datum["sites"][0]["overall_status"], "unknown")
        self.assertIn("datum_mismatch", r_datum["sites"][0]["missing_reasons"])

        # 2. Stale terrain (missing expires_utc)
        r_stale = evaluate_sites_viewing_direction(
            {
                "decision_cutoff_utc": self.cutoff,
                "evidence_kind": "provider",
                "sites": [
                    {
                        "site_id": "st-johns",
                        "track": base_track,
                        "terrain": _fresh_terrain(
                            site_id="st-johns",
                            expires_utc=None,
                            evidence_kind="provider",
                            sectors=[{"azimuth_min_deg": 0.0, "azimuth_max_deg": 360.0, "elevation_deg": 0.0}],
                        ),
                    }
                ],
            }
        )
        self.assertEqual(r_stale["sites"][0]["overall_status"], "unknown")
        self.assertIn("stale_terrain", r_stale["sites"][0]["missing_reasons"])

        # 3. Expired terrain (expires_utc <= cutoff)
        r_exp = evaluate_sites_viewing_direction(
            {
                "decision_cutoff_utc": self.cutoff,
                "evidence_kind": "provider",
                "sites": [
                    {
                        "site_id": "st-johns",
                        "track": base_track,
                        "terrain": _fresh_terrain(
                            site_id="st-johns",
                            expires_utc="2026-12-23T20:59:59Z",
                            evidence_kind="provider",
                            sectors=[{"azimuth_min_deg": 0.0, "azimuth_max_deg": 360.0, "elevation_deg": 0.0}],
                        ),
                    }
                ],
            }
        )
        self.assertEqual(r_exp["sites"][0]["overall_status"], "unknown")
        self.assertIn("stale_terrain", r_exp["sites"][0]["missing_reasons"])
        self.assertIn("expired_terrain", r_exp["sites"][0]["missing_reasons"])

        # 4. Late terrain received 1 second after cutoff (ADR 0001 freeze)
        r_late = evaluate_sites_viewing_direction(
            {
                "decision_cutoff_utc": self.cutoff,
                "evidence_kind": "provider",
                "sites": [
                    {
                        "site_id": "st-johns",
                        "track": base_track,
                        "terrain": _fresh_terrain(
                            site_id="st-johns",
                            received_utc="2026-12-23T21:00:01Z",
                            evidence_kind="provider",
                            sectors=[{"azimuth_min_deg": 0.0, "azimuth_max_deg": 360.0, "elevation_deg": 0.0}],
                        ),
                    }
                ],
            }
        )
        self.assertEqual(r_late["sites"][0]["overall_status"], "unknown")
        self.assertTrue(r_late["sites"][0]["layer_status"]["terrain"]["excluded_late"])
        self.assertIn("late_terrain_after_cutoff", r_late["sites"][0]["missing_reasons"])

        # 5. Building datum mismatch prevents false clearance
        r_bldg_datum = evaluate_sites_viewing_direction(
            {
                "decision_cutoff_utc": self.cutoff,
                "evidence_kind": "simulation",
                "sites": [
                    {
                        "site_id": "st-johns",
                        "track": base_track,
                        "terrain": _fresh_terrain(
                            site_id="st-johns",
                            sectors=[{"azimuth_min_deg": 0.0, "azimuth_max_deg": 360.0, "elevation_deg": 0.0}],
                        ),
                        "buildings": _fresh_buildings(
                            site_id="st-johns",
                            vertical_datum="ellipsoidal",
                            obstacles=[],
                        ),
                    }
                ],
            }
        )
        self.assertEqual(r_bldg_datum["sites"][0]["overall_status"], "unknown")
        self.assertIn("building_datum_mismatch", r_bldg_datum["sites"][0]["missing_reasons"])

    def test_snow_contaminated_and_cloud_masked_lighting_withholds_darkness(self) -> None:
        res = evaluate_sites_viewing_direction(
            {
                "decision_cutoff_utc": self.cutoff,
                "evidence_kind": "simulation",
                "sites": [
                    {
                        "site_id": "whitbourne",
                        "track": [
                            {"utc": "2026-12-23T22:00:00Z", "azimuth_deg": 90.0, "altitude_deg": 25.0},
                            {"utc": "2026-12-23T22:30:00Z", "azimuth_deg": 120.0, "altitude_deg": 25.0},
                        ],
                        "terrain": _fresh_terrain(
                            sectors=[{"azimuth_min_deg": 0.0, "azimuth_max_deg": 360.0, "elevation_deg": 1.0}]
                        ),
                        "lighting": _fresh_lighting(
                            sectors=[
                                {"azimuth_min_deg": 80.0, "azimuth_max_deg": 105.0, "radiance": 0.1, "snow_flag": "snow"},
                                {"azimuth_min_deg": 105.0, "azimuth_max_deg": 130.0, "radiance": 0.1, "cloud_masked": True},
                            ]
                        ),
                    }
                ],
            }
        )
        segs = res["sites"][0]["segments"]
        self.assertEqual(len(segs), 2)
        self.assertFalse(segs[0]["coverage"]["lighting_covered"])
        self.assertEqual(segs[0]["lighting"]["glare_class"], "unknown")
        self.assertIsNone(segs[0]["lighting"]["radiance"])
        self.assertIn("snow_contaminated_lighting", segs[0]["lighting"]["gaps"])
        self.assertFalse(segs[1]["coverage"]["lighting_covered"])
        self.assertEqual(segs[1]["lighting"]["glare_class"], "unknown")
        self.assertIn("cloud_masked_lighting", segs[1]["lighting"]["gaps"])

    def test_below_horizon_and_missing_track_gaps(self) -> None:
        res = evaluate_sites_viewing_direction(
            {
                "decision_cutoff_utc": self.cutoff,
                "event_interval": {
                    "start_utc": "2026-12-23T22:00:00Z",
                    "end_utc": "2026-12-23T23:00:00Z",
                },
                "evidence_kind": "simulation",
                "sites": [
                    {
                        "site_id": "st-johns",
                        "track": [],
                        "terrain": _fresh_terrain(
                            site_id="st-johns",
                            sectors=[{"azimuth_min_deg": 0.0, "azimuth_max_deg": 360.0, "elevation_deg": 0.0}],
                        ),
                    },
                    {
                        "site_id": "whitbourne",
                        "track": [
                            {"utc": "2026-12-23T22:15:00Z", "azimuth_deg": 270.0, "altitude_deg": 5.0},
                            {"utc": "2026-12-23T22:45:00Z", "azimuth_deg": 270.0, "altitude_deg": -5.0},
                        ],
                        "terrain": _fresh_terrain(
                            site_id="whitbourne",
                            sectors=[{"azimuth_min_deg": 0.0, "azimuth_max_deg": 360.0, "elevation_deg": 0.0}],
                        ),
                    },
                ],
            }
        )
        sites = {s["site_id"]: s for s in res["sites"]}
        self.assertEqual(sites["st-johns"]["overall_status"], "unknown")
        self.assertIn("missing_track", sites["st-johns"]["missing_reasons"])
        self.assertEqual(sites["st-johns"]["duration_totals_seconds"]["unknown"], 3600.0)

        wb_segs = sites["whitbourne"]["segments"]
        self.assertEqual([s["status"] for s in wb_segs], ["unknown", "clear", "obstructed", "unknown"])
        self.assertEqual(wb_segs[0]["gaps"], ["missing_track"])
        self.assertEqual(wb_segs[1]["end_utc"], "2026-12-23T22:30:00Z")
        self.assertEqual(wb_segs[2]["start_utc"], "2026-12-23T22:30:00Z")
        self.assertEqual(wb_segs[2]["cause"], "below_horizon")
        self.assertEqual(wb_segs[3]["gaps"], ["missing_track"])

    def test_rejects_private_coordinates_and_ambiguous_dst(self) -> None:
        for bad_key in ("lat", "lon", "lng", "latitude", "longitude", "coordinates", "gps"):
            with self.assertRaises(ViewingDirectionError) as ctx:
                evaluate_sites_viewing_direction(
                    {
                        "decision_cutoff_utc": self.cutoff,
                        "sites": [{"site_id": "whitbourne", bad_key: 47.42}],
                    }
                )
            self.assertEqual(ctx.exception.code, "private_coordinates_forbidden")

        with self.assertRaises(ViewingDirectionError) as ctx_text:
            evaluate_sites_viewing_direction(
                {
                    "decision_cutoff_utc": self.cutoff,
                    "sites": [{"site_id": "whitbourne", "label": "Pin 47.421, -53.532"}],
                }
            )
        self.assertEqual(ctx_text.exception.code, "private_coordinates_forbidden")

        with self.assertRaises(ViewingDirectionError) as ctx_dst:
            evaluate_sites_viewing_direction(
                {
                    "decision_cutoff_utc": "2026-11-01T01:30:00",
                    "sites": [{"site_id": "whitbourne"}],
                }
            )
        self.assertEqual(ctx_dst.exception.code, "ambiguous_dst_instant")

        with self.assertRaises(ViewingDirectionError) as ctx_gap:
            evaluate_sites_viewing_direction(
                {
                    "decision_cutoff_utc": "2026-03-08T02:30:00",
                    "sites": [{"site_id": "whitbourne"}],
                }
            )
        self.assertEqual(ctx_gap.exception.code, "nonexistent_dst_instant")

    def test_loopback_guarded_viewing_direction_route(self) -> None:
        client = TestClient(create_app())
        payload = {
            "decision_cutoff_utc": self.cutoff,
            "evidence_kind": "simulation",
            "sites": [
                {
                    "site_id": "whitbourne",
                    "access_status": "unknown",
                    "track": [
                        {"utc": "2026-12-23T22:00:00Z", "azimuth_deg": 80.0, "altitude_deg": 12.0},
                        {"utc": "2026-12-23T23:00:00Z", "azimuth_deg": 100.0, "altitude_deg": 12.0},
                    ],
                    "terrain": _fresh_terrain(
                        sectors=[
                            {"azimuth_min_deg": 80.0, "azimuth_max_deg": 88.0, "elevation_deg": 2.0},
                            {"azimuth_min_deg": 88.0, "azimuth_max_deg": 94.0, "elevation_deg": 18.0},
                            {"azimuth_min_deg": 94.0, "azimuth_max_deg": 100.0, "elevation_deg": 2.0},
                        ]
                    ),
                }
            ],
        }
        resp = client.post("/avalon/sites/viewing-direction", json=payload)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers["cache-control"], "no-store")
        body = resp.json()
        self.assertEqual(body["schema_version"], SCHEMA_VERSION)
        self.assertEqual([s["status"] for s in body["sites"][0]["segments"]], ["clear", "obstructed", "clear"])
        self.assertEqual(body["sites"][0]["access_status"], "unknown")

        # Security / validation guards
        self.assertEqual(
            client.post(
                "/avalon/sites/viewing-direction",
                json=payload,
                headers={"Origin": "https://evil.invalid"},
            ).status_code,
            403,
        )
        self.assertEqual(
            client.post("/avalon/sites/viewing-direction?foo=bar", json=payload).status_code,
            400,
        )
        self.assertEqual(
            client.post(
                "/avalon/sites/viewing-direction",
                content=b"{}",
                headers={"Content-Type": "text/plain"},
            ).status_code,
            400,
        )
        self.assertEqual(
            client.post(
                "/avalon/sites/viewing-direction",
                content=b'{"decision_cutoff_utc":"2026-12-23T21:00:00Z","decision_cutoff_utc":"2026-12-23T21:00:00Z"}',
                headers={"Content-Type": "application/json"},
            ).status_code,
            400,
        )
        self.assertEqual(
            client.post(
                "/avalon/sites/viewing-direction",
                content=b"[" + b"0," * 150000 + b"0]",
                headers={"Content-Type": "application/json"},
            ).status_code,
            413,
        )
        leak = client.post(
            "/avalon/sites/viewing-direction",
            json={
                "decision_cutoff_utc": self.cutoff,
                "sites": [{"site_id": "whitbourne", "latitude": 47.42}],
            },
        )
        self.assertEqual(leak.status_code, 400)
        self.assertEqual(leak.json()["code"], "private_coordinates_forbidden")


if __name__ == "__main__":
    unittest.main()
