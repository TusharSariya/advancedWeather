"""Regression tests for M6.4.2 local round-trip routing and endpoint."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from poc.map.server.app import create_app
from poc.map.server.avalon.local_routing import (
    DEFAULT_OSRM_REFERENCE_PATH,
    GRAPH_SCHEMA_VERSION,
    PROBABILITY_CLAIM_STATUS,
    SCHEMA_VERSION,
    RoutingValidationError,
    route_round_trip,
)
from poc.map.server.avalon.site_shortlist import (
    REQUIRED_COMPONENTS,
    build_site_shortlist,
)


def _by_id(result: dict, key: str = "routes") -> dict[str, dict]:
    return {entry["site_id"]: entry for entry in result[key]}


def _make_graph(
    edges: list[dict],
    *,
    source_edition: str = "synthetic-avalon-test.osm.pbf",
    pbf_replication_utc: str = "2026-12-20T00:00:00Z",
    received_utc: str | None = "2026-12-20T01:00:00Z",
    expires_utc: str | None = "2027-01-31T00:00:00Z",
    evidence_mode: str = "simulation",
    manifest_sha256: str | None = None,
    max_age_days: int = 30,
) -> dict:
    return {
        "schema_version": GRAPH_SCHEMA_VERSION,
        "graph_id": f"test-graph:{source_edition}",
        "source_edition": source_edition,
        "attribution": "© OpenStreetMap contributors (synthetic test fixture)",
        "licence": "ODbL 1.0",
        "pbf_replication_utc": pbf_replication_utc,
        "received_utc": received_utc,
        "expires_utc": expires_utc,
        "max_age_days": max_age_days,
        "algorithm": "MLD",
        "engine": "osrm-backend@v6.0.0",
        "manifest_sha256": manifest_sha256 or hashlib.sha256(source_edition.encode()).hexdigest(),
        "evidence_mode": evidence_mode,
        "data_kind": "simulated_road_graph" if evidence_mode == "simulation" else "static_osrm_model",
        "edges": edges,
    }


def _full_access_records(
    *,
    basis: str = "simulated",
    released_at: str = "2026-12-23T19:00:00Z",
    received_at: str = "2026-12-23T19:15:00Z",
    valid_from: str = "2026-12-23T21:00:00Z",
    valid_through: str = "2026-12-24T06:00:00Z",
    expires_at: str = "2026-12-24T06:00:00Z",
    prefix: str = "sim",
) -> list[dict]:
    records = []
    for comp in REQUIRED_COMPONENTS:
        direction = "outbound" if comp == "road_endpoint" else ("return" if comp == "exit" else "both")
        rec = {
            "id": f"{prefix}-{comp}-v1",
            "component": comp,
            "direction": direction,
            "vehicle": "passenger_car",
            "basis": basis,
            "source_id": "test-authority",
            "revision": 1,
            "released_at": released_at,
            "received_at": received_at,
            "valid_from": valid_from,
            "valid_through": valid_through,
            "expires_at": expires_at,
            "permission": "allowed",
            "season": "allowed",
            "reservation": "not_required",
        }
        if comp == "gate":
            rec["permitted_from"] = valid_from
            rec["permitted_through"] = valid_through
        records.append(rec)
    return records


def _assert_no_forbidden_keys(obj, path=""):
    forbidden = {"lat", "lon", "lng", "latitude", "longitude", "coordinates", "coord", "coords", "gps"}
    if isinstance(obj, list):
        for i, item in enumerate(obj):
            _assert_no_forbidden_keys(item, f"{path}[{i}]")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            assert k.lower() not in forbidden, f"Forbidden coordinate key leaked at {path}{k}"
            _assert_no_forbidden_keys(v, f"{path}{k}.")


class LocalRoutingTests(unittest.TestCase):
    def setUp(self):
        self.cutoff = "2026-12-23T21:00:00Z"  # 17:30 NST
        self.departure = "2026-12-23T22:00:00Z"  # 18:30 NST
        self.deadline = "2026-12-24T04:00:00Z"  # 00:30 NST next day

    def test_125_minute_trip_fails_90_minute_cap_round_trip(self):
        # Outbound 65 min (3900 s) + return 60 min (3600 s) = 125 min (7500 s)
        # Round-trip cap = 90 min (5400 s) -> MUST FAIL with drive_cap_exceeded
        graph = _make_graph(
            [
                {
                    "edge_id": "out-long",
                    "from_site": "st-johns",
                    "to_site": "distant-site",
                    "duration_seconds": 3900,
                    "distance_meters": 82000,
                },
                {
                    "edge_id": "ret-long",
                    "from_site": "distant-site",
                    "to_site": "st-johns",
                    "duration_seconds": 3600,
                    "distance_meters": 79000,
                },
            ]
        )
        result = route_round_trip(
            {
                "decision_cutoff_utc": self.cutoff,
                "origin_site_id": "st-johns",
                "departure_utc": self.departure,
                "return_deadline_utc": self.deadline,
                "setup_seconds": 900,
                "packup_seconds": 600,
                "max_round_trip_drive_seconds": 5400,  # 90 minutes
                "graph": graph,
                "candidates": [
                    {
                        "site_id": "distant-site",
                        "label": "Distant Site",
                        "kind": "public",
                        "access_disposition": "eligible",
                        "access_status": "verified_open",
                    }
                ],
            }
        )
        site = _by_id(result)["distant-site"]
        self.assertEqual(site["status"], "excluded")
        self.assertEqual(site["route_status"], "excluded")
        self.assertFalse(site["can_recommend"])
        self.assertFalse(site["straight_line_fallback_used"])
        self.assertIn("drive_cap_exceeded", site["reasons"])
        self.assertIn("round_trip_drive_cap_exceeded", site["reasons"])
        sched = site["schedule"]
        self.assertEqual(sched["outbound_drive_seconds"], 3900)
        self.assertEqual(sched["return_drive_seconds"], 3600)
        self.assertEqual(sched["total_drive_seconds"], 7500)
        self.assertEqual(sched["setup_seconds"], 900)
        self.assertEqual(sched["packup_seconds"], 600)
        self.assertEqual(site["probability_claim_status"], PROBABILITY_CLAIM_STATUS)
        self.assertTrue(site["simulated"])

    def test_125_minute_trip_fails_90_minute_cap_outbound_return_and_deadline(self):
        # 125-minute single outbound leg fails 90-minute outbound cap AND 90-minute return deadline window.
        graph = _make_graph(
            [
                {
                    "edge_id": "out-125",
                    "from_site": "st-johns",
                    "to_site": "far-point",
                    "duration_seconds": 7500,  # 125 min
                    "distance_meters": 150000,
                },
                {
                    "edge_id": "ret-125",
                    "from_site": "far-point",
                    "to_site": "st-johns",
                    "duration_seconds": 7500,  # 125 min
                    "distance_meters": 150000,
                },
            ]
        )
        tight_deadline = "2026-12-23T23:30:00Z"  # 90 min total window after 22:00Z departure
        result = route_round_trip(
            {
                "decision_cutoff_utc": self.cutoff,
                "origin_site_id": "st-johns",
                "departure_utc": self.departure,
                "return_deadline_utc": tight_deadline,
                "setup_seconds": 600,
                "packup_seconds": 600,
                "max_outbound_drive_seconds": 5400,  # 90 min
                "max_return_drive_seconds": 5400,  # 90 min
                "graph": graph,
                "candidates": [
                    {
                        "site_id": "far-point",
                        "label": "Far Point",
                        "kind": "public",
                        "access_disposition": "eligible",
                        "access_status": "verified_open",
                    }
                ],
            }
        )
        site = _by_id(result)["far-point"]
        self.assertEqual(site["status"], "excluded")
        self.assertEqual(site["route_status"], "excluded")
        self.assertIn("drive_cap_exceeded", site["reasons"])
        self.assertIn("outbound_drive_cap_exceeded", site["reasons"])
        self.assertIn("return_drive_cap_exceeded", site["reasons"])
        self.assertIn("return_deadline_exceeded", site["reasons"])
        self.assertIn("no_observing_time", site["reasons"])
        # Backwards deadline: 23:30Z - 125 min - 10 min = 21:15Z
        self.assertEqual(site["schedule"]["latest_feasible_finish_utc"], "2026-12-23T21:15:00Z")
        self.assertGreater(
            datetime.fromisoformat(site["schedule"]["return_arrival_utc"].replace("Z", "+00:00")),
            datetime.fromisoformat(tight_deadline.replace("Z", "+00:00")),
        )

    def test_missing_graph_coverage_never_falls_back_to_straight_line(self):
        graph = _make_graph(
            [
                # Only outbound exists for one-way-site; return missing.
                {
                    "edge_id": "out-only",
                    "from_site": "st-johns",
                    "to_site": "one-way-site",
                    "duration_seconds": 1800,
                    "distance_meters": 30000,
                },
                # Null duration edge (OSRM unreachable) must be rejected, never haversine-estimated.
                {
                    "edge_id": "null-out",
                    "from_site": "st-johns",
                    "to_site": "null-edge-site",
                    "duration_seconds": None,
                    "distance_meters": 45000,
                },
                {
                    "edge_id": "null-ret",
                    "from_site": "null-edge-site",
                    "to_site": "st-johns",
                    "duration_seconds": None,
                    "distance_meters": 45000,
                },
            ]
        )
        result = route_round_trip(
            {
                "decision_cutoff_utc": self.cutoff,
                "origin_site_id": "st-johns",
                "departure_utc": self.departure,
                "return_deadline_utc": self.deadline,
                "graph": graph,
                "candidates": [
                    {"site_id": "cape-spear", "label": "Cape Spear", "kind": "public"},
                    {"site_id": "one-way-site", "label": "One Way", "kind": "public"},
                    {"site_id": "null-edge-site", "label": "Null Edge", "kind": "public"},
                ],
            }
        )
        self.assertFalse(result["straight_line_fallback_permitted"])
        routes = _by_id(result)
        for sid in ("cape-spear", "one-way-site", "null-edge-site"):
            entry = routes[sid]
            self.assertEqual(entry["status"], "unavailable")
            self.assertEqual(entry["route_status"], "unavailable")
            self.assertFalse(entry["straight_line_fallback_used"])
            self.assertIsNone(entry["duration_seconds"])
            self.assertIsNone(entry["total_distance_meters"])
            self.assertIn("missing_road_graph_coverage", entry["reasons"])
        self.assertIsNone(routes["cape-spear"]["outbound"])
        self.assertIsNone(routes["cape-spear"]["return"])
        self.assertIsNotNone(routes["one-way-site"]["outbound"])
        self.assertIsNone(routes["one-way-site"]["return"])
        self.assertEqual(result["summary"]["rejected_edges_count"], 2)

    def test_st_johns_whitbourne_reference_738_directed_and_crosses_midnight(self):
        # Use pinned #738 reference.json with zero overrides (offline retained data).
        result = route_round_trip(
            {
                "decision_cutoff_utc": "2026-12-23T21:00:00Z",  # 17:30 NST
                "origin_site_id": "st-johns",
                "departure_utc": "2026-12-23T23:00:00Z",        # 19:30 NST
                "return_deadline_utc": "2026-12-24T05:00:00Z",  # 01:30 NST next day
                "setup_seconds": 900,                           # 15 min
                "packup_seconds": 600,                          # 10 min
                "min_observing_seconds": 1800,                  # 30 min
                "candidates": [
                    {
                        "site_id": "whitbourne",
                        "label": "Whitbourne",
                        "kind": "public",
                        "access_disposition": "unresolved",
                        "access_status": "unknown",
                    }
                ],
            }
        )
        self.assertEqual(result["schema_version"], SCHEMA_VERSION)
        self.assertEqual(result["graph_status"], "ready")
        prov = result["graph_provenance"]
        self.assertEqual(prov["source_edition"], "newfoundland-and-labrador-261201.osm.pbf")
        self.assertEqual(prov["pbf_replication_utc"], "2026-12-01T20:58:13Z")
        self.assertEqual(prov["licence"], "ODbL 1.0")
        self.assertIn("OpenStreetMap", prov["attribution"])
        self.assertEqual(len(prov["manifest_sha256"]), 64)
        self.assertEqual(prov["evidence_mode"], "retained")

        wb = _by_id(result)["whitbourne"]
        self.assertEqual(wb["route_status"], "routed")
        # Access from #836 is preserved: Whitbourne anchor has unknown access.
        self.assertEqual(wb["site_disposition"], "unresolved")
        self.assertEqual(wb["access_status"], "unknown")
        self.assertTrue(wb["confirmation_required"])
        self.assertFalse(wb["can_recommend"])
        self.assertFalse(wb["simulated"])
        self.assertFalse(wb["straight_line_fallback_used"])
        self.assertIn("access_unresolved", wb["reasons"])

        # Directed asymmetry preserved byte-for-byte with #738 reference.json
        self.assertEqual(wb["outbound"]["duration_seconds"], 4179.7)
        self.assertEqual(wb["outbound"]["distance_meters"], 89819.2)
        self.assertEqual(wb["return"]["duration_seconds"], 4112.2)
        self.assertEqual(wb["return"]["distance_meters"], 88619.2)
        self.assertAlmostEqual(wb["outbound"]["snap_offsets_m"][1], 491.1558257, places=5)
        self.assertIsNone(wb["outbound"]["geometry"])
        self.assertEqual(wb["outbound"]["geometry_status"], "unavailable_in_summary_reference")

        sched = wb["schedule"]
        self.assertTrue(sched["crosses_local_midnight"])
        self.assertEqual(sched["departure_local"]["iso"], "2026-12-23T19:30:00-03:30")
        self.assertEqual(sched["return_arrival_local"]["local_date"], "2026-12-24")
        self.assertEqual(sched["outbound_drive_seconds"], 4179.7)
        self.assertEqual(sched["return_drive_seconds"], 4112.2)
        self.assertEqual(sched["total_drive_seconds"], 8291.9)
        self.assertEqual(sched["return_arrival_utc"], "2026-12-24T05:00:00Z")
        self.assertEqual(sched["slack_seconds"], 0)
        # Verify exact backwards deadline math: 05:00Z - 4112.2s - 600s
        expected_latest = (
            datetime(2026, 12, 24, 5, 0, 0, tzinfo=timezone.utc)
            - timedelta(seconds=4112.2 + 600)
        )
        actual_latest = datetime.fromisoformat(sched["latest_feasible_finish_utc"].replace("Z", "+00:00"))
        self.assertAlmostEqual((actual_latest - expected_latest).total_seconds(), 0, places=3)
        _assert_no_forbidden_keys(result)

    def test_preserves_osrm_road_geometry_and_redacts_private_endpoints(self):
        # Multi-hop public route preserves stitched [lon, lat] polyline points & encoded polyline.
        graph = _make_graph(
            [
                {
                    "edge_id": "sj-mid",
                    "from_site": "st-johns",
                    "to_site": "junction-1",
                    "duration_seconds": 1800,
                    "distance_meters": 40000,
                    "geometry": {
                        "points": [[-52.71, 47.56], [-53.10, 47.51]],
                    },
                },
                {
                    "edge_id": "mid-wb",
                    "from_site": "junction-1",
                    "to_site": "whitbourne",
                    "duration_seconds": 2379.7,
                    "distance_meters": 49819.2,
                    "geometry": {
                        "points": [[-53.10, 47.51], [-53.55, 47.42]],
                    },
                },
                {
                    "edge_id": "wb-sj",
                    "from_site": "whitbourne",
                    "to_site": "st-johns",
                    "duration_seconds": 4112.2,
                    "distance_meters": 88619.2,
                    "geometry": {
                        "points": [[-53.55, 47.42], [-53.12, 47.49], [-52.71, 47.56]],
                        "encoded_polyline": "synthetic_encoded_poly_wb_sj",
                    },
                },
                {
                    "edge_id": "sj-custom",
                    "from_site": "st-johns",
                    "to_site": "my-pin",
                    "duration_seconds": 1200,
                    "distance_meters": 15000,
                    "geometry": {"points": [[-52.71, 47.56], [-52.90, 47.55]]},
                },
                {
                    "edge_id": "custom-sj",
                    "from_site": "my-pin",
                    "to_site": "st-johns",
                    "duration_seconds": 1250,
                    "distance_meters": 15500,
                    "geometry": {"points": [[-52.90, 47.55], [-52.71, 47.56]]},
                },
            ]
        )
        result = route_round_trip(
            {
                "decision_cutoff_utc": self.cutoff,
                "origin_site_id": "st-johns",
                "departure_utc": self.departure,
                "return_deadline_utc": self.deadline,
                "setup_seconds": 600,
                "packup_seconds": 600,
                "graph": graph,
                "candidates": [
                    {
                        "site_id": "whitbourne",
                        "label": "Whitbourne",
                        "kind": "public",
                        "access_disposition": "eligible",
                        "access_status": "verified_open",
                    },
                    {
                        "site_id": "my-pin",
                        "label": "Private Pin",
                        "kind": "custom",
                        "access_disposition": "unresolved",
                        "access_status": "unknown",
                    },
                ],
            }
        )
        routes = _by_id(result)
        wb = routes["whitbourne"]
        self.assertEqual(wb["outbound"]["hop_count"], 2)
        self.assertEqual(wb["outbound"]["geometry_status"], "available")
        self.assertEqual(
            wb["outbound"]["geometry"]["points"],
            [[-52.71, 47.56], [-53.10, 47.51], [-53.55, 47.42]],
        )
        self.assertEqual(wb["outbound"]["geometry"]["point_count"], 3)
        self.assertEqual(wb["return"]["geometry"]["encoded_polyline"], "synthetic_encoded_poly_wb_sj")

        # Private/custom pin geometry is redacted from response metadata!
        pin = routes["my-pin"]
        self.assertEqual(pin["route_status"], "routed")
        self.assertIsNone(pin["outbound"]["geometry"])
        self.assertEqual(pin["outbound"]["geometry_status"], "redacted_private_endpoint")
        self.assertIsNone(pin["return"]["geometry"])
        self.assertEqual(pin["return"]["geometry_status"], "redacted_private_endpoint")
        _assert_no_forbidden_keys(result)

    def test_home_baseline_zero_drive_works_without_graph_and_enforces_deadline(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "absent.json"
            result = route_round_trip(
                {
                    "decision_cutoff_utc": self.cutoff,
                    "origin_site_id": "st-johns",
                    "departure_utc": self.departure,
                    "return_deadline_utc": "2026-12-23T23:00:00Z",  # 60 min window
                    "setup_seconds": 600,
                    "packup_seconds": 600,
                    "min_observing_seconds": 1800,
                    "candidates": [
                        {"site_id": "home", "label": "Home (baseline)", "kind": "home"},
                        {"site_id": "whitbourne", "label": "Whitbourne", "kind": "public"},
                    ],
                },
                reference_path=missing,
            )
        self.assertEqual(result["graph_status"], "unavailable")
        self.assertIn("graph_file_missing", result["unavailable_reasons"])
        routes = _by_id(result)
        home = routes["home"]
        self.assertTrue(home["is_baseline"])
        self.assertEqual(home["route_status"], "routed")
        self.assertEqual(home["duration_seconds"], 0)
        self.assertEqual(home["total_distance_meters"], 0)
        self.assertFalse(home["road_geometry_required"])
        self.assertEqual(home["schedule"]["usable_observing_seconds"], 2400)  # 40 min
        wb = routes["whitbourne"]
        self.assertEqual(wb["status"], "unavailable")
        self.assertIsNone(wb["duration_seconds"])
        self.assertFalse(wb["straight_line_fallback_used"])

        # Home deadline violation when desired observing exceeds deadline
        over = route_round_trip(
            {
                "decision_cutoff_utc": self.cutoff,
                "departure_utc": self.departure,
                "return_deadline_utc": "2026-12-23T23:00:00Z",
                "setup_seconds": 900,
                "packup_seconds": 900,
                "desired_observing_seconds": 3600,
                "candidates": [{"site_id": "home", "label": "Home", "kind": "home"}],
            }
        )
        home_over = _by_id(over)["home"]
        self.assertEqual(home_over["status"], "excluded")
        self.assertIn("return_deadline_exceeded", home_over["reasons"])

    def test_road_never_overrides_shortlist_access_excluded_or_unresolved(self):
        shortlist = build_site_shortlist(
            {
                "decision_cutoff_utc": self.cutoff,
                "evidence_mode": "simulation",
                "use_catalogue": False,
                "visit": {
                    "arrival_utc": "2026-12-23T23:10:00Z",
                    "observing_start_utc": "2026-12-23T23:25:00Z",
                    "observing_end_utc": "2026-12-24T00:25:00Z",
                    "packup_end_utc": "2026-12-24T00:35:00Z",
                    "exit_utc": "2026-12-24T00:40:00Z",
                },
                "sites": [
                    {
                        "site_id": "open-site",
                        "label": "Open Site",
                        "kind": "public",
                        "access_records": _full_access_records(prefix="open"),
                    },
                    {
                        "site_id": "closed-site",
                        "label": "Closed Site",
                        "kind": "public",
                        "access_records": _full_access_records(prefix="closed"),
                        "opening_hours": [
                            {
                                "id": "closed-hrs",
                                "basis": "simulated",
                                "released_at": "2026-12-23T18:00:00Z",
                                "received_at": "2026-12-23T18:05:00Z",
                                "valid_from": "2026-12-23T00:00:00Z",
                                "valid_through": "2026-12-25T00:00:00Z",
                                "expires_at": "2026-12-25T00:00:00Z",
                                "rules": [{"days": "all", "open_local": "08:00", "close_local": "18:00"}],
                            }
                        ],
                    },
                    {
                        "site_id": "unknown-site",
                        "label": "Unknown Site",
                        "kind": "public",
                    },
                ],
            }
        )
        graph = _make_graph(
            [
                {"edge_id": "o1", "from_site": "st-johns", "to_site": "open-site", "duration_seconds": 1800, "distance_meters": 25000},
                {"edge_id": "r1", "from_site": "open-site", "to_site": "st-johns", "duration_seconds": 1900, "distance_meters": 26000},
                {"edge_id": "o2", "from_site": "st-johns", "to_site": "closed-site", "duration_seconds": 1200, "distance_meters": 18000},
                {"edge_id": "r2", "from_site": "closed-site", "to_site": "st-johns", "duration_seconds": 1200, "distance_meters": 18000},
                {"edge_id": "o3", "from_site": "st-johns", "to_site": "unknown-site", "duration_seconds": 1500, "distance_meters": 20000},
                {"edge_id": "r3", "from_site": "unknown-site", "to_site": "st-johns", "duration_seconds": 1500, "distance_meters": 20000},
            ]
        )
        result = route_round_trip(
            {
                "decision_cutoff_utc": self.cutoff,
                "origin_site_id": "st-johns",
                "departure_utc": self.departure,
                "return_deadline_utc": self.deadline,
                "setup_seconds": 900,
                "packup_seconds": 600,
                "shortlist": shortlist,
                "graph": graph,
            }
        )
        routes = _by_id(result)
        self.assertEqual(routes["open-site"]["status"], "routed")
        self.assertEqual(routes["open-site"]["site_disposition"], "eligible")
        self.assertTrue(routes["open-site"]["can_recommend"])

        # Closed site stays excluded even though road exists
        self.assertEqual(routes["closed-site"]["status"], "excluded")
        self.assertEqual(routes["closed-site"]["site_disposition"], "excluded")
        self.assertFalse(routes["closed-site"]["can_recommend"])
        self.assertIn("access_excluded", routes["closed-site"]["reasons"])
        self.assertIn("closed_at_arrival", routes["closed-site"]["reasons"])

        # Unknown site stays unresolved even though road exists
        self.assertEqual(routes["unknown-site"]["route_status"], "routed")
        self.assertEqual(routes["unknown-site"]["site_disposition"], "unresolved")
        self.assertEqual(routes["unknown-site"]["access_status"], "unknown")
        self.assertTrue(routes["unknown-site"]["confirmation_required"])
        self.assertFalse(routes["unknown-site"]["can_recommend"])
        self.assertIn("access_unresolved", routes["unknown-site"]["reasons"])

    def test_stale_expired_corrupt_symlink_and_late_cutoff_graph(self):
        # 1. Stale graph (pbf_replication_utc older than max_graph_age_days)
        stale = route_round_trip(
            {
                "decision_cutoff_utc": self.cutoff,
                "departure_utc": self.departure,
                "return_deadline_utc": self.deadline,
                "max_graph_age_days": 7,
                "graph": _make_graph(
                    [{"edge_id": "e1", "from_site": "st-johns", "to_site": "whitbourne", "duration_seconds": 4000, "distance_meters": 80000}],
                    pbf_replication_utc="2026-12-01T00:00:00Z",
                    received_utc="2026-12-01T01:00:00Z",
                ),
                "candidates": [{"site_id": "whitbourne", "label": "Whitbourne", "kind": "public"}],
            }
        )
        self.assertEqual(stale["graph_status"], "stale")
        self.assertIn("graph_stale", stale["unavailable_reasons"])
        self.assertEqual(_by_id(stale)["whitbourne"]["status"], "unavailable")
        self.assertIsNone(_by_id(stale)["whitbourne"]["duration_seconds"])

        # 2. Expired graph
        expired = route_round_trip(
            {
                "decision_cutoff_utc": self.cutoff,
                "departure_utc": self.departure,
                "return_deadline_utc": self.deadline,
                "graph": _make_graph(
                    [{"edge_id": "e1", "from_site": "st-johns", "to_site": "whitbourne", "duration_seconds": 4000, "distance_meters": 80000}],
                    expires_utc="2026-12-23T23:00:00Z",
                ),
                "candidates": [{"site_id": "whitbourne", "label": "Whitbourne", "kind": "public"}],
            }
        )
        self.assertEqual(expired["graph_status"], "expired")
        self.assertIn("graph_expired", expired["unavailable_reasons"])

        # 3. Corrupt manifest digest
        corrupt = route_round_trip(
            {
                "decision_cutoff_utc": self.cutoff,
                "departure_utc": self.departure,
                "return_deadline_utc": self.deadline,
                "expected_manifest_sha256": "0" * 64,
                "graph": _make_graph(
                    [{"edge_id": "e1", "from_site": "st-johns", "to_site": "whitbourne", "duration_seconds": 4000, "distance_meters": 80000}],
                ),
                "candidates": [{"site_id": "whitbourne", "label": "Whitbourne", "kind": "public"}],
            }
        )
        self.assertEqual(corrupt["graph_status"], "unavailable")
        self.assertIn("graph_corrupt_digest", corrupt["unavailable_reasons"])

        # 4. Graph received after decision cutoff (ADR 0001)
        late_graph = route_round_trip(
            {
                "decision_cutoff_utc": self.cutoff,
                "departure_utc": self.departure,
                "return_deadline_utc": self.deadline,
                "graph": _make_graph(
                    [{"edge_id": "e1", "from_site": "st-johns", "to_site": "whitbourne", "duration_seconds": 4000, "distance_meters": 80000}],
                    received_utc="2026-12-23T21:05:00Z",  # 5 min after cutoff
                ),
                "candidates": [{"site_id": "whitbourne", "label": "Whitbourne", "kind": "public"}],
            }
        )
        self.assertEqual(late_graph["graph_status"], "unavailable")
        self.assertIn("graph_after_cutoff", late_graph["unavailable_reasons"])

        # 5. Symlink and corrupt JSON file rejected without silent fallback
        with tempfile.TemporaryDirectory() as tmp:
            bad_json = Path(tmp) / "corrupt.json"
            bad_json.write_text("{not-json", encoding="utf-8")
            corrupt_file = route_round_trip(
                {
                    "decision_cutoff_utc": self.cutoff,
                    "departure_utc": self.departure,
                    "return_deadline_utc": self.deadline,
                    "candidates": [{"site_id": "whitbourne", "label": "Whitbourne", "kind": "public"}],
                },
                reference_path=bad_json,
            )
            self.assertEqual(corrupt_file["graph_status"], "unavailable")
            self.assertIn("graph_invalid", corrupt_file["unavailable_reasons"])

            link = Path(tmp) / "link.json"
            link.symlink_to(DEFAULT_OSRM_REFERENCE_PATH)
            symlink_res = route_round_trip(
                {
                    "decision_cutoff_utc": self.cutoff,
                    "departure_utc": self.departure,
                    "return_deadline_utc": self.deadline,
                    "candidates": [{"site_id": "whitbourne", "label": "Whitbourne", "kind": "public"}],
                },
                reference_path=link,
            )
            self.assertEqual(symlink_res["graph_status"], "unavailable")
            self.assertIn("graph_symlink_forbidden", symlink_res["unavailable_reasons"])

    def test_edge_late_cutoff_and_return_window_closure_detour(self):
        # Late edge received at 21:01Z excluded at 21:00Z cutoff; return shortcut closes during
        # return window so router picks detour and rebuilds schedule.
        graph = _make_graph(
            [
                {
                    "edge_id": "out-ok",
                    "from_site": "st-johns",
                    "to_site": "whitbourne",
                    "duration_seconds": 3600,
                    "distance_meters": 80000,
                },
                {
                    "edge_id": "ret-shortcut",
                    "from_site": "whitbourne",
                    "to_site": "st-johns",
                    "duration_seconds": 3000,
                    "distance_meters": 75000,
                    "closures": [
                        {
                            "start_utc": "2026-12-24T02:00:00Z",
                            "end_utc": "2026-12-24T05:00:00Z",
                            "reason": "Overnight maintenance",
                        }
                    ],
                },
                {
                    "edge_id": "ret-detour",
                    "from_site": "whitbourne",
                    "to_site": "st-johns",
                    "duration_seconds": 4200,
                    "distance_meters": 95000,
                },
                {
                    "edge_id": "late-express",
                    "from_site": "st-johns",
                    "to_site": "whitbourne",
                    "duration_seconds": 1800,
                    "distance_meters": 70000,
                    "released_at": "2026-12-23T21:01:00Z",
                    "received_at": "2026-12-23T21:01:00Z",
                },
            ]
        )
        result = route_round_trip(
            {
                "decision_cutoff_utc": self.cutoff,
                "origin_site_id": "st-johns",
                "departure_utc": self.departure,
                "return_deadline_utc": self.deadline,
                "setup_seconds": 600,
                "packup_seconds": 600,
                "graph": graph,
                "candidates": [{"site_id": "whitbourne", "label": "Whitbourne", "kind": "public"}],
            }
        )
        self.assertEqual(result["late_edges_excluded"], ["late-express"])
        wb = _by_id(result)["whitbourne"]
        self.assertEqual(wb["outbound"]["edge_ids"], ["out-ok"])
        self.assertEqual(wb["outbound"]["duration_seconds"], 3600)
        self.assertEqual(wb["return"]["edge_ids"], ["ret-detour"])
        self.assertEqual(wb["return"]["duration_seconds"], 4200)
        self.assertEqual(wb["schedule"]["total_drive_seconds"], 7800)
        self.assertEqual(wb["schedule"]["return_arrival_utc"], self.deadline)

    def test_outbound_closure_does_not_block_later_return_reopening(self):
        graph = _make_graph(
            [
                {
                    "edge_id": "out-ok",
                    "from_site": "st-johns",
                    "to_site": "whitbourne",
                    "duration_seconds": 3600,
                    "distance_meters": 80000,
                },
                {
                    "edge_id": "ret-reopened",
                    "from_site": "whitbourne",
                    "to_site": "st-johns",
                    "duration_seconds": 3600,
                    "distance_meters": 80000,
                    "closures": [
                        {
                            "start_utc": "2026-12-23T22:00:00Z",
                            "end_utc": "2026-12-23T22:45:00Z",
                        }
                    ],
                },
            ]
        )
        result = route_round_trip(
            {
                "decision_cutoff_utc": self.cutoff,
                "origin_site_id": "st-johns",
                "departure_utc": self.departure,
                "return_deadline_utc": self.deadline,
                "setup_seconds": 600,
                "packup_seconds": 600,
                "graph": graph,
                "candidates": [{"site_id": "whitbourne", "label": "Whitbourne", "kind": "public"}],
            }
        )
        wb = _by_id(result)["whitbourne"]
        self.assertEqual(wb["route_status"], "routed")
        self.assertEqual(wb["return"]["duration_seconds"], 3600)

    def test_rejects_dst_ambiguity_gap_and_private_coordinate_keys(self):
        base = {
            "departure_utc": "2026-11-01T05:00:00Z",
            "return_deadline_utc": "2026-11-01T08:00:00Z",
            "candidates": [{"site_id": "home", "label": "Home", "kind": "home"}],
        }
        with self.assertRaises(RoutingValidationError) as ctx_amb:
            route_round_trip({**base, "decision_cutoff_utc": "2026-11-01T01:30:00"})
        self.assertEqual(ctx_amb.exception.code, "ambiguous_dst_instant")

        with self.assertRaises(RoutingValidationError) as ctx_gap:
            route_round_trip(
                {
                    "decision_cutoff_utc": "2026-03-08T02:30:00",
                    "departure_utc": "2026-03-08T07:00:00Z",
                    "return_deadline_utc": "2026-03-08T09:00:00Z",
                    "candidates": [{"site_id": "home", "label": "Home", "kind": "home"}],
                }
            )
        self.assertEqual(ctx_gap.exception.code, "nonexistent_dst_instant")

        # Disambiguated explicit offsets succeed
        ok = route_round_trip(
            {
                "decision_cutoff_utc": "2026-11-01T01:30:00-02:30",
                "departure_utc": "2026-11-01T01:30:00-03:30",
                "return_deadline_utc": "2026-11-01T03:30:00-03:30",
                "candidates": [{"site_id": "home", "label": "Home", "kind": "home"}],
            }
        )
        self.assertEqual(ok["decision_cutoff_utc"], "2026-11-01T04:00:00Z")
        self.assertEqual(ok["departure_utc"], "2026-11-01T05:00:00Z")

        # Private coordinate keys rejected anywhere in input
        for bad_key in ("lat", "lon", "lng", "latitude", "longitude", "coordinates", "coord", "coords", "gps"):
            with self.assertRaises(RoutingValidationError) as ctx_c:
                route_round_trip(
                    {
                        "decision_cutoff_utc": self.cutoff,
                        "departure_utc": self.departure,
                        "return_deadline_utc": self.deadline,
                        "candidates": [{"site_id": "pin-1", "label": "Pin", bad_key: 47.5}],
                    }
                )
            self.assertEqual(ctx_c.exception.code, "private_coordinates_forbidden")

    def test_route_endpoint_guards_and_no_silent_fallback(self):
        client = TestClient(create_app())
        payload = {
            "decision_cutoff_utc": self.cutoff,
            "origin_site_id": "st-johns",
            "departure_utc": self.departure,
            "return_deadline_utc": self.deadline,
            "setup_seconds": 600,
            "packup_seconds": 600,
            "max_round_trip_drive_seconds": 5400,  # 90 min cap -> Whitbourne (138.2 min) fails!
            "candidates": [
                {"site_id": "home", "label": "Home", "kind": "home"},
                {"site_id": "whitbourne", "label": "Whitbourne", "kind": "public"},
            ],
        }
        resp = client.post("/avalon/routes/round-trip", json=payload)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers["cache-control"], "no-store")
        body = resp.json()
        self.assertEqual(body["schema_version"], SCHEMA_VERSION)
        wb = _by_id(body)["whitbourne"]
        self.assertEqual(wb["status"], "excluded")
        self.assertIn("round_trip_drive_cap_exceeded", wb["reasons"])
        self.assertEqual(body["summary"]["routed_count"], 1)  # home baseline only

        # Loopback / origin / query / content-type / duplicate-key / coordinate guards
        self.assertEqual(
            client.post("/avalon/routes/round-trip", json=payload, headers={"Origin": "https://evil.invalid"}).status_code,
            403,
        )
        self.assertEqual(client.post("/avalon/routes/round-trip?foo=bar", json=payload).status_code, 400)
        self.assertEqual(
            client.post("/avalon/routes/round-trip", content=b"{}", headers={"Content-Type": "text/plain"}).status_code,
            400,
        )
        self.assertEqual(
            client.post(
                "/avalon/routes/round-trip",
                content=b'{"decision_cutoff_utc":"2026-12-23T21:00:00Z","decision_cutoff_utc":"2026-12-23T21:00:00Z"}',
                headers={"Content-Type": "application/json"},
            ).status_code,
            400,
        )
        leak = client.post(
            "/avalon/routes/round-trip",
            json={
                **payload,
                "candidates": [{"site_id": "pin", "label": "Pin", "latitude": 47.56}],
            },
        )
        self.assertEqual(leak.status_code, 400)
        self.assertEqual(leak.json()["code"], "private_coordinates_forbidden")

        # Missing env-configured reference file -> explicit unavailable, ZERO silent fallback
        with tempfile.TemporaryDirectory() as tmp:
            missing = str(Path(tmp) / "missing-ref.json")
            with patch.dict(os.environ, {"AVALON_OSRM_REFERENCE_PATH": missing}):
                r_miss = client.post("/avalon/routes/round-trip", json=payload)
                self.assertEqual(r_miss.status_code, 200)
                miss_body = r_miss.json()
                self.assertEqual(miss_body["graph_status"], "unavailable")
                self.assertIn("graph_file_missing", miss_body["unavailable_reasons"])
                self.assertEqual(_by_id(miss_body)["whitbourne"]["status"], "unavailable")
                self.assertIsNone(_by_id(miss_body)["whitbourne"]["duration_seconds"])


if __name__ == "__main__":
    unittest.main()
