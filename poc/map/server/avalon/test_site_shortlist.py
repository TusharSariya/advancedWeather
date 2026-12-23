"""Regression tests for M6.4.1 public observing site shortlist and routes."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from poc.map.server.app import create_app
from poc.map.server.avalon.site_shortlist import (
    CATALOGUE_SCHEMA_VERSION,
    DEFAULT_REPLAY_CUTOFF_UTC,
    PROBABILITY_CLAIM_STATUS,
    REQUIRED_COMPONENTS,
    SCHEMA_VERSION,
    ShortlistValidationError,
    build_site_shortlist,
    get_public_catalogue,
    load_site_catalogue,
)


def _make_full_access_records(
    *,
    basis: str = "official_notice",
    source_id: str = "test-authority",
    released_at: str = "2026-12-23T19:00:00Z",
    received_at: str = "2026-12-23T19:15:00Z",
    valid_from: str = "2026-12-23T21:00:00Z",
    valid_through: str = "2026-12-24T04:00:00Z",
    expires_at: str = "2026-12-24T04:00:00Z",
    permitted_from: str = "2026-12-23T21:00:00Z",
    permitted_through: str = "2026-12-24T04:00:00Z",
    vehicle: str = "passenger_car",
    revision: int = 1,
    prefix: str = "rec",
    override: dict | None = None,
) -> list[dict]:
    records = []
    for comp in REQUIRED_COMPONENTS:
        direction = "outbound" if comp == "road_endpoint" else ("return" if comp == "exit" else "both")
        rec = {
            "id": f"{prefix}-{comp}-v{revision}",
            "component": comp,
            "direction": direction,
            "vehicle": vehicle,
            "basis": basis,
            "source_id": source_id,
            "revision": revision,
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
            rec["permitted_from"] = permitted_from
            rec["permitted_through"] = permitted_through
        if override and comp in override:
            rec.update(override[comp])
        records.append(rec)
    return records


def _by_id(result: dict, bucket: str) -> dict[str, dict]:
    return {entry["site_id"]: entry for entry in result[bucket]}


class SiteShortlistTests(unittest.TestCase):
    def setUp(self):
        self.cutoff = DEFAULT_REPLAY_CUTOFF_UTC  # 2026-12-23T21:00:00Z (17:30 NST)
        self.visit = {
            "arrival_utc": "2026-12-23T22:00:00Z",       # 18:30 NST
            "observing_start_utc": "2026-12-23T22:15:00Z",
            "observing_end_utc": "2026-12-23T23:15:00Z",
            "packup_end_utc": "2026-12-23T23:30:00Z",    # 20:00 NST
            "exit_utc": "2026-12-23T23:35:00Z",          # 20:05 NST
        }

    def test_default_catalogue_never_grants_unknown_permission(self):
        result = build_site_shortlist(
            {
                "decision_cutoff_utc": self.cutoff,
                "visit": self.visit,
            }
        )
        self.assertEqual(result["schema_version"], SCHEMA_VERSION)
        self.assertEqual(result["display_timezone"], "America/St_Johns")
        self.assertEqual(result["probability_claim_status"], PROBABILITY_CLAIM_STATUS)
        self.assertFalse(result["silent_fallback_permitted"])
        self.assertEqual(result["evidence_status"], "unavailable")
        self.assertEqual(result["eligible"], [])
        self.assertEqual(result["excluded"], [])
        unresolved = _by_id(result, "unresolved")
        for expected_id in ("home", "st-johns", "whitbourne", "cape-spear", "sandy-pond", "ochre-hill", "blue-hill"):
            self.assertIn(expected_id, unresolved)
            self.assertEqual(unresolved[expected_id]["access_status"], "unknown")
            self.assertEqual(unresolved[expected_id]["disposition"], "unresolved")
            self.assertEqual(unresolved[expected_id]["probability_claim_status"], "uncalibrated-withheld")
        # OSM anchors have verified ODbL licence; Parks Canada HTML pages explicitly do not.
        st_johns_prov = unresolved["st-johns"]["source_provenance"][0]
        self.assertTrue(st_johns_prov["licence_verified"])
        self.assertEqual(st_johns_prov["licence"], "ODbL 1.0")
        spear_prov = unresolved["cape-spear"]["source_provenance"][0]
        self.assertFalse(spear_prov["licence_verified"])
        self.assertIn("2026-12-21", spear_prov["checked_utc"])
        # St. John's and Whitbourne anchor UTC -> local NST conversion
        self.assertEqual(result["decision_cutoff_local"]["iso"], "2026-12-23T17:30:00-03:30")
        self.assertEqual(result["visit"]["arrival_local"]["iso"], "2026-12-23T18:30:00-03:30")

    def test_nearby_site_closed_at_arrival_is_excluded(self):
        # Local schedule closes at 18:00 NST; arrival is 18:30 NST.
        result = build_site_shortlist(
            {
                "decision_cutoff_utc": self.cutoff,
                "visit": self.visit,
                "use_catalogue": False,
                "sites": [
                    {
                        "site_id": "nearby-park",
                        "label": "Nearby Day-Use Park",
                        "kind": "public",
                        "access_records": _make_full_access_records(),
                        "opening_hours": [
                            {
                                "id": "nearby-hours-v1",
                                "basis": "official_notice",
                                "released_at": "2026-12-23T18:00:00Z",
                                "received_at": "2026-12-23T18:05:00Z",
                                "valid_from": "2026-12-23T00:00:00Z",
                                "valid_through": "2026-12-25T00:00:00Z",
                                "expires_at": "2026-12-25T00:00:00Z",
                                "rules": [{"days": "all", "open_local": "08:00", "close_local": "18:00"}],
                            }
                        ],
                    }
                ],
            }
        )
        excluded = _by_id(result, "excluded")
        self.assertIn("nearby-park", excluded)
        site = excluded["nearby-park"]
        self.assertEqual(site["access_status"], "closed")
        self.assertIn("closed_at_arrival", site["reasons"])
        self.assertTrue(any("18:30" in msg and "America/St_Johns" in msg for msg in site["explanations"]))
        self.assertEqual(result["eligible"], [])

    def test_site_closing_before_packup_is_excluded(self):
        # Open at arrival (18:30 NST), closes at 19:30 NST before pack-up end (20:00 NST).
        result = build_site_shortlist(
            {
                "decision_cutoff_utc": self.cutoff,
                "visit": self.visit,
                "use_catalogue": False,
                "sites": [
                    {
                        "site_id": "early-close-site",
                        "label": "Early Close Point",
                        "kind": "public",
                        "access_records": _make_full_access_records(),
                        "opening_hours": [
                            {
                                "id": "early-close-v1",
                                "basis": "official_notice",
                                "released_at": "2026-12-23T18:00:00Z",
                                "received_at": "2026-12-23T18:05:00Z",
                                "valid_from": "2026-12-23T00:00:00Z",
                                "valid_through": "2026-12-25T00:00:00Z",
                                "expires_at": "2026-12-25T00:00:00Z",
                                "rules": [{"days": "all", "open_local": "08:00", "close_local": "19:30"}],
                            }
                        ],
                    }
                ],
            }
        )
        excluded = _by_id(result, "excluded")
        self.assertIn("early-close-site", excluded)
        self.assertIn("closes_before_packup", excluded["early-close-site"]["reasons"])
        self.assertTrue(any("19:30" in msg for msg in excluded["early-close-site"]["explanations"]))

    def test_gate_locked_and_seasonal_closure_exclusions(self):
        result = build_site_shortlist(
            {
                "decision_cutoff_utc": self.cutoff,
                "visit": self.visit,
                "use_catalogue": False,
                "sites": [
                    {
                        "site_id": "locked-gate-site",
                        "label": "Locked Gate Site",
                        "kind": "public",
                        "access_records": _make_full_access_records(),
                        "gate": {
                            "id": "gate-lock-1",
                            "basis": "official_notice",
                            "released_at": "2026-12-23T18:00:00Z",
                            "received_at": "2026-12-23T18:10:00Z",
                            "expires_at": "2026-12-25T00:00:00Z",
                            "locked": True,
                            "reason": "Winter vehicle gate locked overnight.",
                        },
                    },
                    {
                        "site_id": "seasonal-site",
                        "label": "Summer Only Overlook",
                        "kind": "public",
                        "access_records": _make_full_access_records(),
                        "seasonal_closures": [
                            {
                                "id": "winter-closure-1",
                                "basis": "official_notice",
                                "released_at": "2026-11-01T12:00:00Z",
                                "received_at": "2026-11-01T12:05:00Z",
                                "expires_at": "2027-05-01T00:00:00Z",
                                "start_local_date": "11-01",
                                "end_local_date": "04-30",
                                "reason": "Closed for winter season.",
                            }
                        ],
                    },
                ],
            }
        )
        excluded = _by_id(result, "excluded")
        self.assertIn("gate_locked", excluded["locked-gate-site"]["reasons"])
        self.assertIn("seasonal_closure", excluded["seasonal-site"]["reasons"])

    def test_gate_closing_before_exit_excludes_site(self):
        # Gate permitted until 23:30Z, exit is 23:35Z.
        result = build_site_shortlist(
            {
                "decision_cutoff_utc": self.cutoff,
                "visit": self.visit,
                "use_catalogue": False,
                "sites": [
                    {
                        "site_id": "tight-gate",
                        "label": "Tight Gate Site",
                        "kind": "public",
                        "access_records": _make_full_access_records(
                            permitted_from="2026-12-23T21:00:00Z",
                            permitted_through="2026-12-23T23:30:00Z",
                        ),
                    }
                ],
            }
        )
        excluded = _by_id(result, "excluded")
        self.assertIn("tight-gate", excluded)
        self.assertIn("closes_before_packup", excluded["tight-gate"]["reasons"])

    def test_unknown_missing_stale_expired_and_conflicting_never_become_permitted(self):
        missing_parking = [r for r in _make_full_access_records(prefix="mp") if r["component"] != "parking"]
        expired_records = _make_full_access_records(prefix="ex", expires_at="2026-12-23T23:00:00Z")
        stale_denial = _make_full_access_records(
            prefix="sd",
            expires_at="2026-12-23T22:30:00Z",
            override={"gate": {"permission": "closed"}},
        )
        unknown_perm = _make_full_access_records(
            prefix="uk",
            override={"walk": {"permission": "unknown"}},
        )
        sim_only = _make_full_access_records(prefix="sim", basis="simulated")
        conflict = _make_full_access_records(prefix="cf") + [
            {
                "id": "cf-gate-deny",
                "component": "gate",
                "direction": "both",
                "vehicle": "passenger_car",
                "basis": "official_notice",
                "source_id": "other-authority",
                "revision": 1,
                "released_at": "2026-12-23T19:20:00Z",
                "received_at": "2026-12-23T19:25:00Z",
                "valid_from": "2026-12-23T21:00:00Z",
                "valid_through": "2026-12-24T04:00:00Z",
                "expires_at": "2026-12-24T04:00:00Z",
                "permission": "closed",
                "season": "allowed",
                "reservation": "not_required",
            }
        ]
        result = build_site_shortlist(
            {
                "decision_cutoff_utc": self.cutoff,
                "visit": self.visit,
                "evidence_mode": "retained",
                "allow_simulation": False,
                "use_catalogue": False,
                "sites": [
                    {"site_id": "no-parking", "label": "No Parking Record", "kind": "public", "access_records": missing_parking},
                    {"site_id": "expired", "label": "Expired Record", "kind": "public", "access_records": expired_records},
                    {"site_id": "stale-denial", "label": "Expired Closure", "kind": "public", "access_records": stale_denial},
                    {"site_id": "unknown-walk", "label": "Unknown Walk", "kind": "public", "access_records": unknown_perm},
                    {"site_id": "sim-in-retained", "label": "Sim Only", "kind": "public", "access_records": sim_only},
                    {"site_id": "conflict", "label": "Conflicting Gate", "kind": "public", "access_records": conflict},
                ],
            }
        )
        self.assertEqual(result["eligible"], [])
        self.assertEqual(result["excluded"], [])
        unresolved = _by_id(result, "unresolved")
        self.assertIn("missing_access_record", unresolved["no-parking"]["reasons"])
        self.assertIn("stale_evidence", unresolved["expired"]["reasons"])
        self.assertIn("stale_evidence", unresolved["stale-denial"]["reasons"])
        self.assertTrue(unresolved["stale-denial"]["stale_denial"])
        self.assertIn("unknown_access", unresolved["unknown-walk"]["reasons"])
        self.assertIn("simulation_only_not_retained", unresolved["sim-in-retained"]["reasons"])
        self.assertIn("conflicting_evidence", unresolved["conflict"]["reasons"])
        for entry in unresolved.values():
            self.assertEqual(entry["access_status"], "unknown")

    def test_positive_upcoming_event_date_simulation_is_clearly_labeled(self):
        # Eligible upcoming event date fixture (2027-01-10 UTC, crossing local evening 2027-01-09 NST)
        visit = {
            "arrival_utc": "2027-01-10T01:30:00Z",       # 2027-01-09 22:00 NST
            "observing_start_utc": "2027-01-10T01:45:00Z",
            "observing_end_utc": "2027-01-10T03:45:00Z", # 2027-01-10 00:15 NST (midnight crossing)
            "packup_end_utc": "2027-01-10T04:00:00Z",    # 2027-01-10 00:30 NST
            "exit_utc": "2027-01-10T04:05:00Z",          # 2027-01-10 00:35 NST
        }
        records = _make_full_access_records(
            basis="simulated",
            released_at="2027-01-09T20:00:00Z",
            received_at="2027-01-09T20:10:00Z",
            valid_from="2027-01-10T00:00:00Z",
            valid_through="2027-01-10T06:00:00Z",
            expires_at="2027-01-10T06:00:00Z",
            permitted_from="2027-01-10T00:00:00Z",
            permitted_through="2027-01-10T06:00:00Z",
        )
        req = {
            "decision_cutoff_utc": "2027-01-09T22:00:00Z",
            "visit": visit,
            "evidence_mode": "simulation",
            "use_catalogue": False,
            "sites": [
                {
                    "site_id": "sim-dark-site",
                    "label": "Simulated Dark Site",
                    "kind": "public",
                    "access_records": records,
                    "opening_hours": [
                        {
                            "id": "overnight-hours",
                            "basis": "simulated",
                            "released_at": "2027-01-09T20:00:00Z",
                            "received_at": "2027-01-09T20:05:00Z",
                            "valid_from": "2027-01-09T00:00:00Z",
                            "valid_through": "2027-01-11T00:00:00Z",
                            "expires_at": "2027-01-11T00:00:00Z",
                            "rules": [{"days": "all", "open_local": "18:00", "close_local": "04:00"}],
                        }
                    ],
                }
            ],
        }
        r1 = build_site_shortlist(req)
        r2 = build_site_shortlist(req)
        self.assertEqual(r1["shortlist_revision"], r2["shortlist_revision"])
        self.assertTrue(r1["visit"]["crosses_local_midnight"])
        eligible = _by_id(r1, "eligible")
        self.assertIn("sim-dark-site", eligible)
        site = eligible["sim-dark-site"]
        self.assertEqual(site["access_status"], "verified_open")
        self.assertEqual(site["evidence_mode"], "simulation")
        self.assertTrue(site["simulated"])
        self.assertEqual(site["reasons"], ["access_verified"])
        self.assertEqual(site["probability_claim_status"], "uncalibrated-withheld")

    def test_home_and_custom_preserved_and_duplicates_merged_without_masking_closure(self):
        result = build_site_shortlist(
            {
                "decision_cutoff_utc": self.cutoff,
                "visit": self.visit,
                "home": {"site_id": "st-johns", "label": "Home (St. John's)", "kind": "home"},
                "custom_candidates": [
                    {
                        "site_id": "my-pin-spear",
                        "label": "Chosen Cape Spear Pin",
                        "alias_of": "cape-spear",
                    },
                    {
                        "site_id": "manual-hill",
                        "label": "Manual Ridge Pin",
                    },
                ],
                "sites": [
                    {
                        "site_id": "stjohns",
                        "label": "St. John's Duplicate",
                        "kind": "public",
                        "access_records": _make_full_access_records(prefix="dup-allow"),
                    },
                    {
                        "site_id": "cape-spear-copy",
                        "label": "Cape Spear",
                        "kind": "public",
                        "spatial_ref": "parks-canada:nl:spear",
                        "gate": {
                            "id": "dup-gate-lock",
                            "basis": "official_notice",
                            "released_at": "2026-12-23T18:00:00Z",
                            "received_at": "2026-12-23T18:05:00Z",
                            "expires_at": "2026-12-25T00:00:00Z",
                            "locked": True,
                            "reason": "Duplicate notice reports locked gate.",
                        },
                    },
                ],
            }
        )
        # 1 home + 2 custom + 2 extra sites + 6 catalogue = 11 inputs
        # Merged: st-johns (home + stjohns + catalogue st-johns = 3 -> 1)
        #         my-pin-spear (custom + cape-spear-copy + catalogue cape-spear = 3 -> 1)
        # Unique sites: st-johns(home), my-pin-spear(custom), manual-hill(custom), whitbourne, sandy-pond, ochre-hill, blue-hill = 7
        self.assertEqual(result["summary"]["total_input_candidates"], 11)
        self.assertEqual(result["summary"]["total_unique_sites"], 7)
        self.assertEqual(result["summary"]["duplicates_removed"], 4)
        self.assertTrue(len(result["deduplication_log"]) >= 2)

        eligible = _by_id(result, "eligible")
        self.assertIn("st-johns", eligible)
        self.assertEqual(eligible["st-johns"]["kind"], "home")
        self.assertEqual(eligible["st-johns"]["candidate_roles"], ["home", "public"])

        excluded = _by_id(result, "excluded")
        self.assertIn("my-pin-spear", excluded)
        self.assertEqual(excluded["my-pin-spear"]["kind"], "custom")
        self.assertEqual(excluded["my-pin-spear"]["candidate_roles"], ["custom", "public"])
        self.assertIn("gate_locked", excluded["my-pin-spear"]["reasons"])

        unresolved = _by_id(result, "unresolved")
        self.assertIn("manual-hill", unresolved)
        self.assertEqual(unresolved["manual-hill"]["kind"], "custom")

    def test_decision_cutoff_excludes_late_closure_and_late_permission(self):
        base_records = _make_full_access_records(prefix="gate-base")
        late_closure = {
            "id": "late-gate-closure",
            "component": "gate",
            "direction": "both",
            "vehicle": "passenger_car",
            "basis": "official_notice",
            "source_id": "test-authority",
            "revision": 2,
            "supersedes": "gate-base-gate-v1",
            "released_at": "2026-12-23T20:59:00Z",
            "received_at": "2026-12-23T21:01:00Z",  # After 21:00Z cutoff
            "valid_from": "2026-12-23T21:00:00Z",
            "valid_through": "2026-12-24T04:00:00Z",
            "expires_at": "2026-12-24T04:00:00Z",
            "permission": "closed",
            "season": "allowed",
            "reservation": "not_required",
        }
        late_allow = _make_full_access_records(
            prefix="late-allow",
            released_at="2026-12-23T20:55:00Z",
            received_at="2026-12-23T21:05:00Z",  # After 21:00Z cutoff
        )
        req_base = {
            "visit": self.visit,
            "use_catalogue": False,
            "sites": [
                {"site_id": "cutoff-site", "label": "Cutoff Site", "kind": "public", "access_records": base_records + [late_closure]},
                {"site_id": "late-open-site", "label": "Late Open Site", "kind": "public", "access_records": late_allow},
            ],
        }
        at_2100 = build_site_shortlist({**req_base, "decision_cutoff_utc": "2026-12-23T21:00:00Z"})
        self.assertIn("cutoff-site", _by_id(at_2100, "eligible"))
        self.assertIn("late-open-site", _by_id(at_2100, "unresolved"))
        self.assertIn("late-gate-closure", at_2100["late_records_excluded"])
        self.assertEqual(_by_id(at_2100, "unresolved")["late-open-site"]["access_status"], "unknown")

        # At 21:01Z, the superseding closure is known and excludes cutoff-site.
        at_2101 = build_site_shortlist({**req_base, "decision_cutoff_utc": "2026-12-23T21:01:00Z"})
        self.assertIn("cutoff-site", _by_id(at_2101, "excluded"))
        self.assertNotIn("late-gate-closure", at_2101["late_records_excluded"])
        # Late allow received at 21:05Z is still excluded at 21:01Z.
        self.assertIn("late-open-site", _by_id(at_2101, "unresolved"))

    def test_missing_and_stale_catalogue_prevent_silent_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does-not-exist.json"
            res = build_site_shortlist(
                {"decision_cutoff_utc": self.cutoff, "visit": self.visit},
                catalogue_path=missing,
            )
            self.assertEqual(res["evidence_status"], "unavailable")
            self.assertFalse(res["silent_fallback_permitted"])
            self.assertIn("catalogue_file_missing", res["unavailable_reasons"])
            self.assertEqual(res["eligible"], [])
            self.assertEqual(res["unresolved"], [])

            bad = Path(tmp) / "bad.json"
            bad.write_text("{not valid json", encoding="utf-8")
            res_bad = build_site_shortlist(
                {"decision_cutoff_utc": self.cutoff, "visit": self.visit},
                catalogue_path=bad,
            )
            self.assertEqual(res_bad["evidence_status"], "unavailable")
            self.assertIn("catalogue_file_invalid", res_bad["unavailable_reasons"])

            # Symlink rejected
            real = Path(tmp) / "real.json"
            real.write_text(json.dumps(get_public_catalogue()), encoding="utf-8")
            link = Path(tmp) / "link.json"
            link.symlink_to(real)
            res_link = build_site_shortlist(
                {"decision_cutoff_utc": self.cutoff, "visit": self.visit},
                catalogue_path=link,
            )
            self.assertEqual(res_link["evidence_status"], "unavailable")
            self.assertIn("catalogue_symlink_forbidden", res_link["unavailable_reasons"])

            # Stale catalogue (> 7 days old) flagged explicitly
            stale_cat = Path(tmp) / "stale.json"
            stale_cat.write_text(
                json.dumps(
                    {
                        "schema_version": CATALOGUE_SCHEMA_VERSION,
                        "catalogue_id": "old-cat",
                        "checked_utc": "2026-12-01T00:00:00Z",
                        "max_age_days": 7,
                        "sites": [{"site_id": "old-site", "label": "Old Site", "kind": "public"}],
                    }
                ),
                encoding="utf-8",
            )
            res_stale = build_site_shortlist(
                {"decision_cutoff_utc": self.cutoff, "visit": self.visit},
                catalogue_path=stale_cat,
            )
            self.assertEqual(res_stale["evidence_status"], "stale")
            self.assertIn("catalogue_stale", res_stale["unavailable_reasons"])
            self.assertIn("catalogue_stale", _by_id(res_stale, "unresolved")["old-site"]["reasons"])

        # use_catalogue=False with no caller sites -> unavailable, never falls back.
        empty_res = build_site_shortlist(
            {"decision_cutoff_utc": self.cutoff, "visit": self.visit, "use_catalogue": False}
        )
        self.assertEqual(empty_res["evidence_status"], "unavailable")
        self.assertIn("site_catalogue_missing", empty_res["unavailable_reasons"])

    def test_rejects_ambiguous_dst_and_private_coordinates(self):
        # Ambiguous fall-back wall time without offset
        with self.assertRaises(ShortlistValidationError) as ctx:
            build_site_shortlist(
                {"decision_cutoff_utc": "2026-11-01T01:30:00", "visit": self.visit}
            )
        self.assertEqual(ctx.exception.code, "ambiguous_dst_instant")

        # Spring-forward gap wall time without offset
        with self.assertRaises(ShortlistValidationError) as ctx_gap:
            build_site_shortlist(
                {"decision_cutoff_utc": "2026-03-08T02:30:00", "visit": self.visit}
            )
        self.assertEqual(ctx_gap.exception.code, "nonexistent_dst_instant")

        # Disambiguated explicit offset succeeds
        res = build_site_shortlist(
            {
                "decision_cutoff_utc": "2026-11-01T01:30:00-02:30",
                "visit": {
                    "arrival_utc": "2026-11-01T01:30:00-03:30",
                    "packup_end_utc": "2026-11-01T02:30:00-03:30",
                },
            }
        )
        self.assertEqual(res["decision_cutoff_utc"], "2026-11-01T04:00:00Z")
        self.assertEqual(res["visit"]["arrival_utc"], "2026-11-01T05:00:00Z")

        # Private coordinate keys rejected in home/custom/sites
        for bad_key in ("lat", "lon", "lng", "latitude", "longitude", "coordinates", "gps"):
            with self.assertRaises(ShortlistValidationError) as ctx_coord:
                build_site_shortlist(
                    {
                        "decision_cutoff_utc": self.cutoff,
                        "visit": self.visit,
                        "custom_candidates": [{"site_id": "pin-1", "label": "Pin", bad_key: 47.5}],
                    }
                )
            self.assertEqual(ctx_coord.exception.code, "private_coordinates_forbidden")

    def test_routes_shortlist_and_catalogue_endpoints(self):
        client = TestClient(create_app())

        cat_resp = client.get("/avalon/sites/catalogue")
        self.assertEqual(cat_resp.status_code, 200)
        self.assertEqual(cat_resp.headers["cache-control"], "no-store")
        self.assertEqual(cat_resp.json()["schema_version"], CATALOGUE_SCHEMA_VERSION)

        payload = {
            "decision_cutoff_utc": self.cutoff,
            "visit": self.visit,
            "custom_candidates": [{"site_id": "my-pin", "label": "Manual Pin"}],
        }
        resp = client.post("/avalon/sites/shortlist", json=payload)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers["cache-control"], "no-store")
        body = resp.json()
        self.assertEqual(body["schema_version"], SCHEMA_VERSION)
        self.assertEqual(body["eligible"], [])
        self.assertIn("my-pin", _by_id(body, "unresolved"))

        # Loopback / origin / query / content-type / duplicate-key / coordinate guards
        self.assertEqual(
            client.post("/avalon/sites/shortlist", json=payload, headers={"Origin": "https://evil.invalid"}).status_code,
            403,
        )
        self.assertEqual(client.post("/avalon/sites/shortlist?foo=bar", json=payload).status_code, 400)
        self.assertEqual(
            client.post("/avalon/sites/shortlist", content=b"{}", headers={"Content-Type": "text/plain"}).status_code,
            400,
        )
        self.assertEqual(
            client.post(
                "/avalon/sites/shortlist",
                content=b'{"decision_cutoff_utc":"2026-12-23T21:00:00Z","decision_cutoff_utc":"2026-12-23T21:00:00Z"}',
                headers={"Content-Type": "application/json"},
            ).status_code,
            400,
        )
        # Invalid timestamp / ambiguous DST -> 400
        bad_ts = client.post(
            "/avalon/sites/shortlist",
            json={"decision_cutoff_utc": "2026-11-01T01:30:00", "visit": self.visit},
        )
        self.assertEqual(bad_ts.status_code, 400)
        self.assertEqual(bad_ts.json()["code"], "ambiguous_dst_instant")

        # Private coordinate leak -> 400
        leak = client.post(
            "/avalon/sites/shortlist",
            json={
                "decision_cutoff_utc": self.cutoff,
                "visit": self.visit,
                "home": {"site_id": "home", "label": "Home", "latitude": 47.56},
            },
        )
        self.assertEqual(leak.status_code, 400)
        self.assertEqual(leak.json()["code"], "private_coordinates_forbidden")

        # Configured missing external catalogue env var -> 503 on catalogue, unavailable on shortlist
        with tempfile.TemporaryDirectory() as tmp:
            missing = str(Path(tmp) / "missing-cat.json")
            with patch.dict(os.environ, {"AVALON_SITE_CATALOGUE_PATH": missing}):
                r_cat = client.get("/avalon/sites/catalogue")
                self.assertEqual(r_cat.status_code, 503)
                self.assertEqual(r_cat.json()["evidence_status"], "unavailable")
                r_short = client.post("/avalon/sites/shortlist", json=payload)
                self.assertEqual(r_short.status_code, 200)
                self.assertEqual(r_short.json()["evidence_status"], "unavailable")
                self.assertIn("catalogue_file_missing", r_short.json()["unavailable_reasons"])


if __name__ == "__main__":
    unittest.main()
