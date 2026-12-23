"""Regression tests for Avalon multi-edition event index (M6.2.1 / #827)."""

from __future__ import annotations

import json
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from .event_catalogue import EVENT_CATEGORY_MAP, EVENT_CLASSES, event_category
from .event_index import (
    CATEGORIES,
    INDEX_VERSION,
    CoverageSpan,
    EventAdapterRegistry,
    EventEdition,
    EventIndex,
    EventIndexError,
    EventQuery,
    HorizonProfile,
    HorizonSector,
    SkyPoint,
    deduplicate_editions,
    default_event_index,
    intersect_site_horizon,
)
from .routes import register


def _edition(
    event_id: str = "evt-alpha",
    *,
    title: str = "Alpha Event",
    category: str = "eclipse",
    provider_id: str = "prov-a",
    provider_edition: str = "ed-1",
    revision: str = "r1",
    revision_seq: int = 1,
    release_utc: str | None = "2026-12-23T19:50:00Z",
    received_utc: str | None = "2026-12-23T20:00:00Z",
    valid_start_utc: str = "2026-12-24T02:00:00Z",
    valid_end_utc: str = "2026-12-24T05:00:00Z",
    expires_utc: str | None = "2026-12-25T00:00:00Z",
    evidence_kind: str = "provider",
    site_ids: tuple[str, ...] = ("st-johns", "whitbourne"),
    sky_tracks: dict | None = None,
    tags: tuple[str, ...] = ("eclipse", "avalon"),
) -> EventEdition:
    return EventEdition(
        event_id=event_id,
        title=title,
        category=category,
        provider_id=provider_id,
        provider_edition=provider_edition,
        revision=revision,
        revision_seq=revision_seq,
        release_utc=release_utc,
        received_utc=received_utc,
        valid_start_utc=valid_start_utc,
        valid_end_utc=valid_end_utc,
        expires_utc=expires_utc,
        evidence_kind=evidence_kind,
        site_ids=site_ids,
        sky_tracks=sky_tracks or {},
        tags=tags,
    )


def _coverage(
    *,
    provider_id: str = "prov-a",
    categories: tuple[str, ...] = ("eclipse",),
    start_utc: str = "2026-12-24T00:00:00Z",
    end_utc: str = "2026-12-25T00:00:00Z",
    site_ids: tuple[str, ...] = ("st-johns", "whitbourne"),
    evidence_kind: str = "provider",
    received_utc: str | None = "2026-12-23T19:00:00Z",
    expires_utc: str | None = "2026-12-26T00:00:00Z",
) -> CoverageSpan:
    return CoverageSpan(
        provider_id=provider_id,
        categories=categories,
        start_utc=start_utc,
        end_utc=end_utc,
        site_ids=site_ids,
        evidence_kind=evidence_kind,
        received_utc=received_utc,
        expires_utc=expires_utc,
    )


class _DummyPluginAdapter:
    def __init__(self, provider_id: str, categories: tuple[str, ...], evidence_kind: str = "provider", *, fail: bool = False):
        self.provider_id = provider_id
        self.categories = categories
        self.evidence_kind = evidence_kind
        self._fail = fail

    def coverage(self):
        if self._fail:
            raise RuntimeError("boom")
        return [_coverage(provider_id=self.provider_id, categories=self.categories, evidence_kind=self.evidence_kind)]

    def editions(self, *, start_utc, end_utc, decision_cutoff_utc, site_ids, plan_kind, as_of_utc):
        if self._fail:
            raise RuntimeError("boom")
        return [_edition(event_id=f"{self.provider_id}-evt", category=self.categories[0], provider_id=self.provider_id)]


class EventIndexTest(unittest.TestCase):
    def test_dedup_two_editions_before_cutoff_and_one_after_cutoff(self):
        v1 = _edition(provider_edition="ed-1", revision="r1", revision_seq=1,
                      release_utc="2026-12-23T19:50:00Z", received_utc="2026-12-23T20:00:00Z")
        v2 = _edition(provider_edition="ed-2", revision="r2", revision_seq=2,
                      release_utc="2026-12-23T20:20:00Z", received_utc="2026-12-23T20:30:00Z")
        v3 = _edition(provider_edition="ed-3", revision="r3", revision_seq=3,
                      release_utc="2026-12-23T21:10:00Z", received_utc="2026-12-23T21:30:00Z")

        index = EventIndex()
        index.add_coverage(_coverage())
        for ed in (v3, v1, v2):
            index.add_edition(ed)

        res = index.query(EventQuery(
            start_utc="2026-12-24T00:00:00Z",
            end_utc="2026-12-24T12:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            categories=("eclipse",),
        ))
        self.assertEqual(res["version"], INDEX_VERSION)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(len(res["events"]), 1)
        self.assertEqual(res["events"][0]["provider_edition"], "ed-2")
        self.assertEqual(res["events"][0]["revision"], "r2")
        self.assertEqual(res["deduplication"]["input_editions"], 3)
        self.assertEqual(res["deduplication"]["eligible_events"], 1)
        self.assertEqual(res["deduplication"]["late_excluded_count"], 1)
        self.assertEqual(
            [row["revision"] for row in res["deduplication"]["superseded_editions"]],
            ["r1"],
        )
        self.assertEqual(
            [(row["revision"], row["reason"]) for row in res["deduplication"]["excluded_editions"]],
            [("r3", "receipt_after_cutoff")],
        )
        self.assertFalse(res["silent_fallback_permitted"])
        self.assertEqual(res["probability_claim_status"], "none")

        # Advancing cutoff past v3 promotes v3 and supersedes v1 + v2.
        res_late = index.query(EventQuery(
            start_utc="2026-12-24T00:00:00Z",
            end_utc="2026-12-24T12:00:00Z",
            decision_cutoff_utc="2026-12-23T21:45:00Z",
            categories=("eclipse",),
        ))
        self.assertEqual(len(res_late["events"]), 1)
        self.assertEqual(res_late["events"][0]["revision"], "r3")
        self.assertEqual(res_late["deduplication"]["late_excluded_count"], 0)
        self.assertEqual(len(res_late["deduplication"]["superseded_editions"]), 2)

    def test_dedup_deterministic_tie_breaking_and_exclusion_reasons(self):
        t = "2026-12-23T20:00:00Z"
        a = _edition(provider_edition="ed-1", revision="r1", revision_seq=1, received_utc=t, release_utc="2026-12-23T19:50:00Z")
        b = _edition(provider_edition="ed-1", revision="r2", revision_seq=2, received_utc=t, release_utc="2026-12-23T19:50:00Z")
        r_ab = deduplicate_editions([a, b], "2026-12-23T21:00:00Z")
        r_ba = deduplicate_editions([b, a], "2026-12-23T21:00:00Z")
        self.assertEqual(r_ab["eligible"][0].revision, "r2")
        self.assertEqual(r_ba["eligible"][0].revision, "r2")

        late_release = _edition(event_id="e-rel", release_utc="2026-12-23T21:05:00Z", received_utc="2026-12-23T20:50:00Z")
        clock_conflict = _edition(event_id="e-clk", release_utc="2026-12-23T20:30:00Z", received_utc="2026-12-23T20:20:00Z")
        missing_receipt = _edition(event_id="e-mis", received_utc=None)
        res = deduplicate_editions([late_release, clock_conflict, missing_receipt], "2026-12-23T21:00:00Z")
        self.assertEqual(res["eligible"], [])
        reasons = {row["event_id"]: row["reason"] for row in res["excluded"]}
        self.assertEqual(reasons, {
            "e-rel": "release_after_cutoff",
            "e-clk": "clock_conflict",
            "e-mis": "missing_receipt",
        })
        # Clock conflict when release <= cutoff but release > received:
        conflict_only = _edition(event_id="e-clk2", release_utc="2026-12-23T20:30:00Z", received_utc="2026-12-23T20:20:00Z")
        res2 = deduplicate_editions([conflict_only], "2026-12-23T21:00:00Z")
        self.assertEqual(res2["excluded"][0]["reason"], "clock_conflict")

    def test_expired_latest_edition_never_falls_back_to_older_edition(self):
        v1 = _edition(revision="r1", revision_seq=1, received_utc="2026-12-23T19:00:00Z", expires_utc="2026-12-25T00:00:00Z")
        v2 = _edition(revision="r2", revision_seq=2, received_utc="2026-12-23T20:00:00Z", expires_utc="2026-12-23T20:30:00Z")
        index = EventIndex()
        index.add_coverage(_coverage())
        index.add_edition(v1)
        index.add_edition(v2)

        res = index.query(EventQuery(
            start_utc="2026-12-24T00:00:00Z",
            end_utc="2026-12-24T12:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            categories=("eclipse",),
        ))
        self.assertEqual(res["status"], "expired")
        self.assertEqual(res["events"], [])
        self.assertEqual(len(res["unavailable_events"]), 1)
        self.assertEqual(res["unavailable_events"][0]["revision"], "r2")
        self.assertEqual(res["unavailable_events"][0]["eligibility"]["status"], "expired")
        self.assertFalse(res["unavailable_events"][0]["eligibility"]["eligible"])
        self.assertIn("snapshot_expired", res["unavailable_events"][0]["eligibility"]["reasons"])

    def test_empty_search_vs_coverage_missing_vs_partial_vs_stale_vs_expired(self):
        index = EventIndex()
        index.add_coverage(_coverage(
            categories=("eclipse",),
            start_utc="2026-12-24T00:00:00Z",
            end_utc="2026-12-24T12:00:00Z",
            site_ids=("st-johns", "whitbourne"),
            expires_utc="2026-12-26T00:00:00Z",
        ))
        index.add_coverage(_coverage(
            provider_id="prov-stale",
            categories=("comet",),
            start_utc="2026-12-24T00:00:00Z",
            end_utc="2026-12-24T12:00:00Z",
            expires_utc=None,
        ))
        index.add_coverage(_coverage(
            provider_id="prov-exp",
            categories=("aurora",),
            start_utc="2026-12-24T00:00:00Z",
            end_utc="2026-12-24T12:00:00Z",
            expires_utc="2026-12-23T20:00:00Z",
        ))
        index.add_coverage(_coverage(
            provider_id="prov-sj-only",
            categories=("deep_sky",),
            start_utc="2026-12-24T00:00:00Z",
            end_utc="2026-12-24T12:00:00Z",
            site_ids=("st-johns",),
        ))
        index.add_edition(_edition(event_id="eclipse-1", title="Solar Partial", category="eclipse"))

        # 1. In-coverage search matching nothing => empty_search
        empty = index.query(EventQuery(
            q="nonexistent-target",
            start_utc="2026-12-24T00:00:00Z",
            end_utc="2026-12-24T12:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            categories=("eclipse",),
        ))
        self.assertEqual(empty["status"], "empty_search")
        self.assertEqual(empty["coverage"]["status"], "covered")

        # 2. Out-of-range date => coverage_missing
        out_of_range = index.query(EventQuery(
            start_utc="2027-02-01T00:00:00Z",
            end_utc="2027-02-02T00:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            categories=("eclipse",),
        ))
        self.assertEqual(out_of_range["status"], "coverage_missing")
        self.assertEqual(out_of_range["coverage"]["status"], "missing")

        # 3. Unindexed category inside covered window => coverage_missing
        unindexed_cat = index.query(EventQuery(
            start_utc="2026-12-24T00:00:00Z",
            end_utc="2026-12-24T12:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            categories=("occultation",),
        ))
        self.assertEqual(unindexed_cat["status"], "coverage_missing")
        self.assertEqual(unindexed_cat["coverage"]["missing_categories"], ["occultation"])

        # 4. Window extending past coverage => coverage_partial with explicit uncovered_gaps
        partial_time = index.query(EventQuery(
            start_utc="2026-12-24T00:00:00Z",
            end_utc="2026-12-25T00:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            categories=("eclipse",),
        ))
        self.assertEqual(partial_time["status"], "coverage_partial")
        self.assertEqual(
            partial_time["coverage"]["uncovered_gaps"],
            [{"start_utc": "2026-12-24T12:00:00Z", "end_utc": "2026-12-25T00:00:00Z"}],
        )

        # 5. Only one of two requested sites covered => coverage_partial
        partial_site = index.query(EventQuery(
            start_utc="2026-12-24T00:00:00Z",
            end_utc="2026-12-24T12:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            categories=("deep_sky",),
            site_ids=("st-johns", "whitbourne"),
        ))
        self.assertEqual(partial_site["status"], "coverage_partial")
        self.assertEqual(partial_site["coverage"]["missing_sites"], ["whitbourne"])

        # 6. Stale coverage (no expiry) => stale
        stale = index.query(EventQuery(
            start_utc="2026-12-24T00:00:00Z",
            end_utc="2026-12-24T12:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            categories=("comet",),
        ))
        self.assertEqual(stale["status"], "stale")

        # 7. Expired coverage => expired
        expired = index.query(EventQuery(
            start_utc="2026-12-24T00:00:00Z",
            end_utc="2026-12-24T12:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            categories=("aurora",),
        ))
        self.assertEqual(expired["status"], "expired")

    def test_no_silent_fallback_from_provider_to_simulation(self):
        index = EventIndex()
        index.add_coverage(_coverage(evidence_kind="simulation"))
        index.add_edition(_edition(evidence_kind="simulation"))

        res = index.query(EventQuery(
            start_utc="2026-12-24T00:00:00Z",
            end_utc="2026-12-24T12:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            categories=("eclipse",),
            evidence_kinds=("provider",),
        ))
        self.assertEqual(res["status"], "coverage_missing")
        self.assertEqual(res["events"], [])
        self.assertFalse(res["silent_fallback_permitted"])
        self.assertEqual(res["probability_claim_status"], "none")

    def test_two_site_horizon_intersection_and_local_midnight_crossing(self):
        sj_track = (
            SkyPoint("2026-12-24T02:00:00Z", 100.0, 5.0),   # below 10° horizon
            SkyPoint("2026-12-24T03:00:00Z", 110.0, 15.0),  # crosses 10° at 02:30Z (23:00 NST Dec 23)
            SkyPoint("2026-12-24T04:00:00Z", 120.0, 15.0),  # visible
            SkyPoint("2026-12-24T05:00:00Z", 130.0, 5.0),   # crosses 10° at 04:30Z (01:00 NST Dec 24)
        )
        wb_track = (
            SkyPoint("2026-12-24T02:00:00Z", 95.0, 8.0),
            SkyPoint("2026-12-24T03:00:00Z", 105.0, 22.0),
            SkyPoint("2026-12-24T04:00:00Z", 115.0, 20.0),
            SkyPoint("2026-12-24T05:00:00Z", 125.0, 12.0),
        )
        sj_horizon = HorizonProfile(
            site_id="st-johns",
            sectors=(HorizonSector(90.0, 140.0, 10.0, source="synthetic-sj-dem"),),
            source="synthetic-sj-dem",
            edition="v1",
            valid_start_utc="2026-12-01T00:00:00Z",
            valid_end_utc="2027-01-31T00:00:00Z",
        )
        wb_horizon = HorizonProfile(
            site_id="whitbourne",
            sectors=(HorizonSector(90.0, 140.0, 6.0, source="synthetic-wb-dem"),),
            source="synthetic-wb-dem",
            edition="v1",
            valid_start_utc="2026-12-01T00:00:00Z",
            valid_end_utc="2027-01-31T00:00:00Z",
        )
        index = EventIndex()
        index.add_coverage(_coverage(categories=("planets",)))
        index.register_horizon(sj_horizon)
        index.register_horizon(wb_horizon)
        index.add_edition(_edition(
            event_id="planet-cross-midnight",
            category="planets",
            sky_tracks={"st-johns": sj_track, "whitbourne": wb_track},
        ))

        res = index.query(EventQuery(
            start_utc="2026-12-24T00:00:00Z",
            end_utc="2026-12-24T06:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            categories=("planets",),
            site_ids=("st-johns", "whitbourne"),
        ))
        self.assertEqual(res["status"], "ok")
        vis = res["events"][0]["site_visibility"]
        sj = vis["st-johns"]
        wb = vis["whitbourne"]
        self.assertEqual(sj["visibility_status"], "visible")
        self.assertEqual(wb["visibility_status"], "visible")
        self.assertEqual(len(sj["visibility_intervals"]), 1)
        iv = sj["visibility_intervals"][0]
        self.assertEqual(iv["start_utc"], "2026-12-24T02:30:00Z")
        self.assertEqual(iv["end_utc"], "2026-12-24T04:30:00Z")
        self.assertEqual(iv["duration_seconds"], 7200.0)
        self.assertEqual(iv["start_local"]["local_date"], "2026-12-23")
        self.assertEqual(iv["end_local"]["local_date"], "2026-12-24")
        self.assertTrue(iv["crosses_local_midnight"])
        self.assertEqual(iv["compass_start"], "E")
        self.assertEqual(iv["compass_end"], "SE")
        self.assertEqual(sj["source_dates"]["horizon_source"], "synthetic-sj-dem")
        # Whitbourne has lower horizon so visible across entire 02:00Z-05:00Z track
        self.assertEqual(wb["visibility_intervals"][0]["start_utc"], "2026-12-24T02:00:00Z")
        self.assertEqual(wb["visibility_intervals"][0]["end_utc"], "2026-12-24T05:00:00Z")
        self.assertEqual(wb["source_dates"]["horizon_source"], "synthetic-wb-dem")

    def test_missing_horizon_or_track_stays_unknown_and_never_borrows(self):
        track = (SkyPoint("2026-12-24T02:00:00Z", 120.0, 20.0),)
        sj_horizon = HorizonProfile(
            site_id="st-johns",
            sectors=(HorizonSector(0.0, 360.0, 5.0, source="sj-dem"),),
            source="sj-dem",
        )
        # Missing horizon for whitbourne must NOT borrow st-johns horizon
        wb_missing = intersect_site_horizon("whitbourne", track, None)
        self.assertEqual(wb_missing["visibility_status"], "unknown")
        self.assertEqual(wb_missing["horizon_status"], "unknown")
        self.assertEqual(wb_missing["visibility_intervals"], [])
        self.assertIn("missing_horizon_profile", wb_missing["missing_reasons"])

        # Mismatched site horizon must stay unknown
        wb_mismatch = intersect_site_horizon("whitbourne", track, sj_horizon)
        self.assertEqual(wb_mismatch["visibility_status"], "unknown")
        self.assertIn("horizon_site_mismatch", wb_mismatch["missing_reasons"])

        # Missing track stays unknown even when horizon exists
        sj_no_track = intersect_site_horizon("st-johns", None, sj_horizon)
        self.assertEqual(sj_no_track["visibility_status"], "unknown")
        self.assertIn("missing_site_track", sj_no_track["missing_reasons"])

        # Unknown gap in horizon splits intervals without interpolating across it
        gapped_horizon = HorizonProfile(
            site_id="st-johns",
            sectors=(
                HorizonSector(90.0, 110.0, 5.0, source="dem"),
                HorizonSector(110.0, 130.0, 5.0, source="dem", gaps=("unmeasured_tree_line",)),
                HorizonSector(130.0, 150.0, 5.0, source="dem"),
            ),
            source="dem",
        )
        gapped_track = (
            SkyPoint("2026-12-24T02:00:00Z", 100.0, 20.0),
            SkyPoint("2026-12-24T03:00:00Z", 120.0, 25.0),
            SkyPoint("2026-12-24T04:00:00Z", 140.0, 22.0),
        )
        res = intersect_site_horizon("st-johns", gapped_track, gapped_horizon)
        self.assertEqual(res["visibility_status"], "partial")
        self.assertEqual(len(res["visibility_intervals"]), 2)
        self.assertIn("unmeasured_tree_line", res["missing_reasons"])

    def test_wraparound_north_sector_and_min_clearance(self):
        horizon = HorizonProfile(
            site_id="st-johns",
            sectors=(HorizonSector(315.0, 45.0, 10.0, source="north-ridge"),),
            source="north-ridge",
        )
        track = (
            SkyPoint("2026-12-24T02:00:00Z", 350.0, 14.0),  # clearance 4° (< 5°)
            SkyPoint("2026-12-24T03:00:00Z", 10.0, 20.0),   # clearance 10° (>= 5°)
            SkyPoint("2026-12-24T04:00:00Z", 180.0, 30.0),  # outside north sector -> unknown
        )
        res = intersect_site_horizon("st-johns", track, horizon, min_clearance_deg=5.0)
        self.assertEqual([b["classification"] for b in res["bearings"]], ["below_clearance", "visible", "unknown"])
        self.assertEqual(res["visibility_status"], "partial")

    def test_adapter_registry_and_category_map(self):
        self.assertEqual(set(EVENT_CATEGORY_MAP.keys()), set(EVENT_CLASSES.keys()))
        for key in EVENT_CLASSES:
            self.assertIn(event_category(key), CATEGORIES)

        reg = EventAdapterRegistry()
        good = _DummyPluginAdapter("good-plugin", ("meteor_shower",))
        bad = _DummyPluginAdapter("bad-plugin", ("custom",), fail=True)
        reg.register(good)
        reg.register(bad)
        with self.assertRaises(EventIndexError):
            reg.register(good)

        index = EventIndex(registry=reg)
        res = index.query(EventQuery(
            start_utc="2026-12-24T00:00:00Z",
            end_utc="2026-12-24T12:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
        ))
        self.assertEqual(res["status"], "ok")
        self.assertEqual([e["event_id"] for e in res["events"]], ["good-plugin-evt"])
        self.assertEqual({err["provider_id"] for err in res["coverage"]["adapter_errors"]}, {"bad-plugin"})

    def test_default_index_retained_horizons_and_negative_cases(self):
        index = default_event_index()
        # Retained moon/sun bundle: decision made at 2026-12-23T01:00Z, inspected at 2026-12-23T21:00Z
        res = index.query(EventQuery(
            start_utc="2026-12-23T00:00:00Z",
            end_utc="2026-12-23T03:00:00Z",
            decision_cutoff_utc="2026-12-23T01:00:00Z",
            as_of_utc="2026-12-23T21:00:00Z",
            categories=("moon_dark_sky",),
            evidence_kinds=("retained",),
        ))
        self.assertEqual(res["status"], "ok")
        ids = {e["event_id"] for e in res["events"]}
        self.assertEqual(ids, {"horizons-sun-2026-12-23", "horizons-moon-2026-12-23"})
        for event in res["events"]:
            self.assertEqual(event["evidence_kind"], "retained")
            for site_id in ("st-johns", "whitbourne"):
                sv = event["site_visibility"][site_id]
                self.assertEqual(sv["horizon_status"], "unknown")
                self.assertEqual(sv["visibility_status"], "unknown")
                self.assertTrue(len(sv["bearings"]) > 0)

        # Same bundle after expiry (2026-12-30) MUST flip to expired
        exp = index.query(EventQuery(
            start_utc="2026-12-23T00:00:00Z",
            end_utc="2026-12-23T03:00:00Z",
            decision_cutoff_utc="2026-12-23T01:00:00Z",
            as_of_utc="2026-12-30T00:00:00Z",
            categories=("moon_dark_sky",),
            evidence_kinds=("retained",),
        ))
        self.assertEqual(exp["status"], "expired")
        self.assertEqual(exp["events"], [])
        self.assertEqual(len(exp["unavailable_events"]), 2)

        # Bundled Jupiter lacks expires_utc => honestly stale (missing_expires)
        jup = index.query(EventQuery(
            start_utc="2027-01-10T00:00:00Z",
            end_utc="2027-01-10T05:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            categories=("planets",),
            evidence_kinds=("retained",),
        ))
        self.assertEqual(jup["status"], "stale")
        self.assertEqual(jup["events"], [])
        self.assertEqual(jup["unavailable_events"][0]["event_id"], "horizons-jupiter-2027-01-10")
        self.assertIn("missing_expires", jup["unavailable_events"][0]["eligibility"]["reasons"])

        # Asking for provider evidence never falls back to simulation or retained
        prov = index.query(EventQuery(
            start_utc="2026-12-24T17:58:00Z",
            end_utc="2026-12-24T18:06:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            categories=("eclipse",),
            evidence_kinds=("provider",),
        ))
        self.assertEqual(prov["status"], "coverage_missing")
        self.assertEqual(prov["events"], [])

    def test_routes_get_post_and_security_guards(self):
        app = FastAPI()
        register(app)
        idx = EventIndex()
        idx.add_coverage(_coverage(categories=("eclipse",)))
        idx.add_edition(_edition(revision="r1", revision_seq=1, received_utc="2026-12-23T20:00:00Z"))
        idx.add_edition(_edition(revision="r2", revision_seq=2, received_utc="2026-12-23T20:30:00Z"))
        idx.add_edition(_edition(revision="r3", revision_seq=3, received_utc="2026-12-23T21:30:00Z"))
        app.state.event_index = idx
        client = TestClient(app)

        base_params = {
            "start_utc": "2026-12-24T00:00:00Z",
            "end_utc": "2026-12-24T12:00:00Z",
            "decision_cutoff_utc": "2026-12-23T21:00:00Z",
            "category": "eclipse",
            "site_ids": "st-johns,whitbourne",
            "plan_kind": "upcoming",
        }
        r = client.get("/avalon/events/query", params=base_params)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.headers["cache-control"], "no-store")
        body = r.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(len(body["events"]), 1)
        self.assertEqual(body["events"][0]["revision"], "r2")

        # Empty search via GET
        r_empty = client.get("/avalon/events/query", params={**base_params, "q": "not-found"})
        self.assertEqual(r_empty.status_code, 200)
        self.assertEqual(r_empty.json()["status"], "empty_search")

        # Missing coverage via POST
        r_miss = client.post("/avalon/events/query", json={
            "start_utc": "2027-03-01T00:00:00Z",
            "end_utc": "2027-03-02T00:00:00Z",
            "decision_cutoff_utc": "2026-12-23T21:00:00Z",
            "categories": ["comet"],
            "site_ids": ["st-johns"],
        })
        self.assertEqual(r_miss.status_code, 200)
        self.assertEqual(r_miss.json()["status"], "coverage_missing")

        # Repeated query params accepted for site_ids
        r_rep = client.get("/avalon/events/query", params=[
            ("start_utc", "2026-12-24T00:00:00Z"),
            ("end_utc", "2026-12-24T12:00:00Z"),
            ("decision_cutoff_utc", "2026-12-23T21:00:00Z"),
            ("site_ids", "st-johns"),
            ("site_ids", "whitbourne"),
        ])
        self.assertEqual(r_rep.status_code, 200)
        self.assertEqual(r_rep.json()["query"]["site_ids"], ["st-johns", "whitbourne"])

        # Negative timestamp & DST checks -> 400
        for bad_ts in (
            "2026-12-23T21:00:00",        # naive
            "2026-11-01T01:30:00",        # ambiguous fall-back in America/St_Johns
            "2026-03-08T02:30:00",        # nonexistent spring-forward gap
            "not-a-timestamp",
        ):
            with self.subTest(bad_ts=bad_ts):
                resp = client.get("/avalon/events/query", params={**base_params, "decision_cutoff_utc": bad_ts})
                self.assertEqual(resp.status_code, 400)

        # Private coordinate rejection without echoing coordinate values
        r_priv = client.get("/avalon/events/query", params={**base_params, "latitude": "47.123456"})
        self.assertEqual(r_priv.status_code, 400)
        self.assertEqual(r_priv.json()["code"], "private_coordinates_forbidden")
        self.assertNotIn("47.123456", r_priv.text)

        r_raw_q = client.get("/avalon/events/query", params={**base_params, "q": "47.1234,-52.7654"})
        self.assertEqual(r_raw_q.status_code, 400)
        self.assertNotIn("47.1234", r_raw_q.text)

        # Unknown site / category / plan_kind -> 400
        self.assertEqual(client.get("/avalon/events/query", params={**base_params, "site_ids": "home"}).status_code, 400)
        self.assertEqual(client.get("/avalon/events/query", params={**base_params, "category": "bogus"}).status_code, 400)
        self.assertEqual(client.get("/avalon/events/query", params={**base_params, "plan_kind": "bogus"}).status_code, 400)

        # Cross-site / bad origin guards -> 403
        self.assertEqual(
            client.get("/avalon/events/query", params=base_params, headers={"sec-fetch-site": "cross-site"}).status_code,
            403,
        )
        self.assertEqual(
            client.get("/avalon/events/query", params=base_params, headers={"origin": "https://evil.example"}).status_code,
            403,
        )

        # Malformed JSON / duplicate keys / oversized body -> 400 / 413
        self.assertEqual(
            client.post("/avalon/events/query", content=b"{bad", headers={"content-type": "application/json"}).status_code,
            400,
        )
        dup_body = b'{"start_utc":"2026-12-24T00:00:00Z","start_utc":"2026-12-24T01:00:00Z"}'
        self.assertEqual(
            client.post("/avalon/events/query", content=dup_body, headers={"content-type": "application/json"}).status_code,
            400,
        )
        huge = json.dumps({"q": "a" * 9000}).encode()
        self.assertEqual(
            client.post("/avalon/events/query", content=huge, headers={"content-type": "application/json"}).status_code,
            413,
        )


if __name__ == "__main__":
    unittest.main()
