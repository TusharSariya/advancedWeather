"""Regression tests for the V4 live observing plan adapter (M6.5.1 / #837)."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import tempfile
from unittest import TestCase

from fastapi.testclient import TestClient

from poc.map.server.app import create_app
from .event_index import CoverageSpan, EventEdition, EventIndex, HorizonProfile, HorizonSector, SkyPoint
from .observing_plan import DISPLAY_TIMEZONE, PLAN_SCHEMA_VERSION
from .provider_cache_policy import (
    BudgetCeilings,
    CacheKey,
    FetchResult,
    PricingDeclaration,
    ProviderCachePolicy,
    TransferRequest,
    TransferRights,
)
from .v4_live_adapter import (
    LIVE_REQUEST_SCHEMA_VERSION,
    LiveAdapterError,
    PINNED_REPLAY_ENDPOINT,
    PINNED_REPLAY_ISSUE,
    REPLAY_NEGATIVE_CUTOFF_UTC,
    build_live_v4_request,
    resolve_live_request_payload,
)
from .v4_replay import default_settings


ENDPOINT = "/avalon/v4/live-request"
FORBIDDEN_OUTPUT_KEYS = {"lat", "lon", "lng", "latitude", "longitude", "coordinates", "coord", "coords", "gps"}


def _make_plan(
    *,
    plan_id: str = "live-plan-jupiter-01",
    plan_kind: str = "live",
    event_id: str = "jupiter-live-2026-12-24",
    event_class: str = "planet",
    target_id: str = "jupiter",
    evidence_kind: str = "provider",
    provider_source: str = "weathernext-3",
    provider_edition: str | None = "wn3-rev-20261223",
    release_utc: str | None = "2026-12-23T18:00:00Z",
    receipt_utc: str | None = "2026-12-23T19:00:00Z",
    expires_utc: str | None = "2026-12-30T00:00:00Z",
    candidate_sites: list[str] | None = None,
    start_utc: str = "2026-12-23T22:00:00Z",
    end_utc: str = "2026-12-24T00:00:00Z",
    cutoff_utc: str = REPLAY_NEGATIVE_CUTOFF_UTC,
    replay_ref: dict | None = None,
    switch_hurdle: float = 0.15,
    timing_mode: str = "continuous",
    scheduled_exposure_seconds: float | None = None,
) -> dict:
    return {
        "schema_version": PLAN_SCHEMA_VERSION,
        "plan_id": plan_id,
        "plan_kind": plan_kind,
        "replay_ref": replay_ref,
        "event": {
            "event_id": event_id,
            "event_class": event_class,
            "target_id": target_id,
            "evidence_kind": evidence_kind,
            "provider": {
                "source_id": provider_source,
                "edition": provider_edition,
                "release_utc": release_utc,
                "receipt_utc": receipt_utc,
                "expires_utc": expires_utc,
                "content_sha256": "a" * 64,
            },
        },
        "observer": {
            "origin_ref": {
                "kind": "public-site",
                "id": "st-johns",
                "label": "St. John's",
                "private_coordinates_redacted": True,
            },
            "candidate_site_ids": candidate_sites if candidate_sites is not None else ["st-johns", "whitbourne"],
            "map_pin_ref": None,
            "display_timezone": DISPLAY_TIMEZONE,
        },
        "observing_mode": {
            "method": "visual",
            "timing_mode": timing_mode,
            "minimum_continuous_seconds": 600,
            "scheduled_exposure_seconds": scheduled_exposure_seconds,
            "band": "visible",
            "path_models": ["stationary", "advected", "advected-wide", "strips"],
        },
        "interval": {
            "start_utc": start_utc,
            "end_utc": end_utc,
            "display_timezone": DISPLAY_TIMEZONE,
        },
        "decision_cutoff": {
            "cutoff_utc": cutoff_utc,
        },
        "constraints": {
            "setup_minutes": 15,
            "pack_up_minutes": 10,
            "cooldown_minutes": 0,
            "max_outbound_drive_seconds": 3600,
            "preferred_round_trip_drive_hours": 1,
            "return_deadline_utc": "2026-12-27T06:00:00Z",
            "darkness_preference": "astronomical",
            "min_horizon_clearance_deg": 15,
            "switch_hurdle": switch_hurdle,
            "prices": {"drive": 0.08, "excess": 0, "wait": 0, "regret": 0},
            "legacy_sensitivity": {"strictness": 1, "goal_minutes": 20, "delay_weight": 0},
        },
    }


def _make_replay_ref(*, issue: int = PINNED_REPLAY_ISSUE, expires_utc: str | None = "2026-12-30T03:22:10Z",
                     explicit: bool = True) -> dict:
    return {
        "issue": issue,
        "pin_id": "wn3-739-pin-2026-12-23",
        "source_receipt_utc": "2026-12-23T03:36:28.113539Z",
        "expires_utc": expires_utc,
        "explicit_selection": explicit,
    }


def _make_event_index() -> EventIndex:
    idx = EventIndex()
    for site_id in ("st-johns", "whitbourne"):
        idx.register_horizon(
            HorizonProfile(
                site_id=site_id,
                sectors=(HorizonSector(0.0, 360.0, 5.0, 6.0, source="synthetic-horizon-profile"),),
                source="synthetic-horizon-profile",
                edition="h-v1",
            )
        )
    idx.add_coverage(
        CoverageSpan(
            provider_id="test-ephemeris-provider",
            categories=("planets", "comet"),
            start_utc="2026-12-23T00:00:00Z",
            end_utc="2026-12-28T00:00:00Z",
            site_ids=("st-johns", "whitbourne"),
            evidence_kind="provider",
            release_utc="2026-12-23T12:00:00Z",
            received_utc="2026-12-23T12:05:00Z",
            expires_utc="2026-12-30T00:00:00Z",
        )
    )
    idx.add_edition(
        EventEdition(
            event_id="jupiter-live-2026-12-24",
            title="Jupiter live window",
            category="planets",
            provider_id="test-ephemeris-provider",
            provider_edition="eph-ed-1",
            revision="r1",
            revision_seq=1,
            release_utc="2026-12-23T12:00:00Z",
            received_utc="2026-12-23T12:10:00Z",
            valid_start_utc="2026-12-23T22:00:00Z",
            valid_end_utc="2026-12-24T01:00:00Z",
            expires_utc="2026-12-30T00:00:00Z",
            evidence_kind="provider",
            target_id="jupiter",
            site_ids=("st-johns", "whitbourne"),
            content_sha256="b" * 64,
            sky_tracks={
                "st-johns": (
                    SkyPoint("2026-12-23T22:00:00Z", 120.0, 28.0),
                    SkyPoint("2026-12-24T00:00:00Z", 145.0, 38.0),
                ),
                "whitbourne": (
                    SkyPoint("2026-12-23T22:00:00Z", 121.0, 27.5),
                    SkyPoint("2026-12-24T00:00:00Z", 146.0, 37.5),
                ),
            },
        )
    )
    idx.add_edition(
        EventEdition(
            event_id="comet-live-2026-12-26",
            title="Comet live window",
            category="comet",
            provider_id="test-ephemeris-provider",
            provider_edition="eph-ed-2",
            revision="r2",
            revision_seq=2,
            release_utc="2026-12-23T12:00:00Z",
            received_utc="2026-12-23T12:20:00Z",
            valid_start_utc="2026-12-26T00:00:00Z",
            valid_end_utc="2026-12-26T03:00:00Z",
            expires_utc="2026-12-30T00:00:00Z",
            evidence_kind="provider",
            target_id="comet-demo",
            site_ids=("st-johns", "whitbourne"),
            content_sha256="c" * 64,
            sky_tracks={
                "st-johns": (SkyPoint("2026-12-26T01:00:00Z", 250.0, 32.0),),
                "whitbourne": (SkyPoint("2026-12-26T01:00:00Z", 251.0, 31.5),),
            },
        )
    )
    return idx


def _store_weather(
    cache: ProviderCachePolicy,
    *,
    provider_id: str = "weathernext-3",
    product_id: str = "cloud_cover",
    footprint: str = "st-johns",
    field: str = "total_cloud_cover",
    member_id: str = "member-00",
    revision: str = "wn3-rev-20261223",
    release_utc: str = "2026-12-23T18:00:00Z",
    received_utc: str = "2026-12-23T19:00:00Z",
    valid_start_utc: str = "2026-12-23T22:00:00Z",
    valid_end_utc: str = "2026-12-24T00:00:00Z",
    expires_utc: str = "2026-12-30T00:00:00Z",
    evidence_kind: str = "provider",
    payload: bytes = b"SECRET-RAW-PROVIDER-BYTES",
    metadata: dict | None = None,
) -> CacheKey:
    key = CacheKey(
        provider_id=provider_id,
        product_id=product_id,
        spatial_footprint=footprint,
        field=field,
        member_id=member_id,
        revision=revision,
        valid_start_utc=valid_start_utc,
        valid_end_utc=valid_end_utc,
        release_utc=release_utc,
    )
    req = TransferRequest(
        key=key,
        expires_utc=expires_utc,
        estimated_bytes=len(payload) + 64,
        pricing=PricingDeclaration("free_public", unit_rate_usd=0, estimated_cost_usd=0),
        rights=TransferRights(licence="CC-BY-4.0", store_allowed=True, share_allowed=False, attribution="Test Provider"),
        units="1",
        evidence_kind=evidence_kind,
        metadata=metadata,
    )
    cache.get_or_fetch(
        req,
        lambda: FetchResult(payload=payload, received_utc=received_utc, release_utc=release_utc, expires_utc=expires_utc),
        now_utc="2026-12-23T19:00:00Z",
    )
    return key


def _assert_no_forbidden_keys(obj: object, path: str = "") -> None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key.lower() in FORBIDDEN_OUTPUT_KEYS:
                raise AssertionError(f"Forbidden coordinate key leaked into output at {path}{key}")
            _assert_no_forbidden_keys(value, f"{path}{key}.")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _assert_no_forbidden_keys(item, f"{path}[{idx}].")


class V4LiveAdapterTests(TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "cache.sqlite3"
        self.cache = ProviderCachePolicy(
            self.db_path,
            ceilings=BudgetCeilings(max_requests=64, max_bytes=1024 * 1024, max_cost_usd=0),
            now_fn=lambda: "2026-12-23T19:00:00Z",
        )
        self.index = _make_event_index()

    def tearDown(self):
        self._tmp.cleanup()

    def _populate_paired_weather(
        self,
        *,
        valid_start_utc: str = "2026-12-23T22:00:00Z",
        valid_end_utc: str = "2026-12-24T00:00:00Z",
        revision: str = "wn3-rev-20261223",
    ) -> list[CacheKey]:
        keys = []
        for member_id in ("member-00", "member-01"):
            for site_id in ("st-johns", "whitbourne"):
                keys.append(
                    _store_weather(
                        self.cache,
                        footprint=site_id,
                        member_id=member_id,
                        revision=revision,
                        valid_start_utc=valid_start_utc,
                        valid_end_utc=valid_end_utc,
                    )
                )
        return keys

    def test_two_distinct_plans_produce_distinct_traces_and_inputs(self):
        self._populate_paired_weather(
            valid_start_utc="2026-12-23T22:00:00Z", valid_end_utc="2026-12-24T00:00:00Z", revision="rev-jup"
        )
        self._populate_paired_weather(
            valid_start_utc="2026-12-26T00:00:00Z", valid_end_utc="2026-12-26T02:00:00Z", revision="rev-comet"
        )
        plan_a = _make_plan(
            plan_id="plan-jupiter",
            event_id="jupiter-live-2026-12-24",
            event_class="planet",
            target_id="jupiter",
            provider_edition="rev-jup",
            start_utc="2026-12-23T22:00:00Z",
            end_utc="2026-12-24T00:00:00Z",
        )
        plan_b = _make_plan(
            plan_id="plan-comet",
            event_id="comet-live-2026-12-26",
            event_class="comet",
            target_id="comet-demo",
            provider_edition="rev-comet",
            start_utc="2026-12-26T00:00:00Z",
            end_utc="2026-12-26T02:00:00Z",
        )
        req_a1 = build_live_v4_request(plan_a, event_index=self.index, weather_cache=self.cache)
        req_a2 = build_live_v4_request(plan_a, event_index=self.index, weather_cache=self.cache)
        req_b = build_live_v4_request(plan_b, event_index=self.index, weather_cache=self.cache)

        # Determinism for identical inputs.
        self.assertEqual(req_a1["request_id"], req_a2["request_id"])
        self.assertEqual(req_a1["trace_id"], req_a2["trace_id"])
        self.assertEqual(req_a1["schema_version"], LIVE_REQUEST_SCHEMA_VERSION)
        self.assertEqual(req_a1["mode"], "live_plan")
        self.assertEqual(req_a1["status"], "ready")
        self.assertTrue(req_a1["v4_inputs_ready"])
        self.assertFalse(req_a1["replay_selected"])
        self.assertIsNone(req_a1["replay_target"])
        self.assertFalse(req_a1["demo_fallback_used"])
        self.assertFalse(req_a1["silent_fallback_permitted"])
        self.assertEqual(req_a1["weather"]["paired_member_ids"], ["member-00", "member-01"])
        self.assertEqual(req_a1["display_timezone"], DISPLAY_TIMEZONE)
        self.assertIn("cutoff_local", req_a1["plan"]["decision_cutoff"])

        # Raw bytes & coordinates never leak into output.
        serialized = json.dumps(req_a1)
        self.assertNotIn("SECRET-RAW-PROVIDER-BYTES", serialized)
        _assert_no_forbidden_keys(req_a1)

        # Distinct plans MUST produce distinct traces, request IDs, and resolved payloads.
        self.assertEqual(req_b["status"], "ready")
        self.assertNotEqual(req_a1["trace_id"], req_b["trace_id"])
        self.assertNotEqual(req_a1["request_id"], req_b["request_id"])
        self.assertNotEqual(req_a1["plan"]["revision"], req_b["plan"]["revision"])
        self.assertNotEqual(
            req_a1["event"]["resolved_edition"]["event_id"],
            req_b["event"]["resolved_edition"]["event_id"],
        )
        self.assertNotEqual(
            [r["revision"] for r in req_a1["weather"]["eligible_revisions"]],
            [r["revision"] for r in req_b["weather"]["eligible_revisions"]],
        )

        # Changing only observer V4 settings changes trace_id & v4_settings_sha256.
        plan_c = _make_plan(
            plan_id="plan-jupiter",
            event_id="jupiter-live-2026-12-24",
            event_class="planet",
            target_id="jupiter",
            provider_edition="rev-jup",
            start_utc="2026-12-23T22:00:00Z",
            end_utc="2026-12-24T00:00:00Z",
            timing_mode="scheduled",
            scheduled_exposure_seconds=300,
        )
        req_c = build_live_v4_request(plan_c, event_index=self.index, weather_cache=self.cache)
        self.assertNotEqual(req_a1["trace_id"], req_c["trace_id"])
        self.assertNotEqual(req_a1["v4_settings_sha256"], req_c["v4_settings_sha256"])

    def test_missing_inputs_never_silently_load_739_two_town_demo(self):
        plan = _make_plan(
            candidate_sites=["st-johns", "whitbourne"],
            cutoff_utc=REPLAY_NEGATIVE_CUTOFF_UTC,
        )
        # Missing both EventIndex and ProviderCachePolicy.
        missing_both = build_live_v4_request(plan, event_index=None, weather_cache=None)
        self.assertEqual(missing_both["mode"], "live_plan")
        self.assertEqual(missing_both["status"], "unavailable")
        self.assertFalse(missing_both["v4_inputs_ready"])
        self.assertFalse(missing_both["replay_selected"])
        self.assertIsNone(missing_both["replay_target"])
        self.assertFalse(missing_both["demo_fallback_used"])
        gap_codes = {g["code"] for g in missing_both["gaps"]}
        self.assertIn("event_index_unavailable", gap_codes)
        self.assertIn("weather_cache_unavailable", gap_codes)
        self.assertNotIn(PINNED_REPLAY_ENDPOINT, json.dumps(missing_both))

        # Empty EventIndex and empty ProviderCachePolicy at the #837 negative-case cutoff.
        empty_idx = EventIndex()
        missing_data = build_live_v4_request(plan, event_index=empty_idx, weather_cache=self.cache)
        self.assertEqual(missing_data["status"], "unavailable")
        self.assertFalse(missing_data["v4_inputs_ready"])
        self.assertFalse(missing_data["replay_selected"])
        self.assertIsNone(missing_data["replay_target"])
        codes = {g["code"] for g in missing_data["gaps"]}
        self.assertIn("event_coverage_missing", codes)
        self.assertIn("weather_revision_missing", codes)

    def test_expired_late_revoked_and_simulation_weather_blocked(self):
        plan = _make_plan(cutoff_utc=REPLAY_NEGATIVE_CUTOFF_UTC)

        # Late receipt (received AFTER 21:00Z cutoff).
        for site_id in ("st-johns", "whitbourne"):
            _store_weather(
                self.cache,
                footprint=site_id,
                revision="rev-late",
                received_utc="2026-12-23T21:15:00Z",
                release_utc="2026-12-23T20:00:00Z",
                expires_utc="2026-12-30T00:00:00Z",
            )
        late_res = build_live_v4_request(plan, event_index=self.index, weather_cache=self.cache)
        self.assertEqual(late_res["status"], "unavailable")
        self.assertFalse(late_res["v4_inputs_ready"])
        self.assertEqual(late_res["weather"]["reason"], "receipt_after_cutoff")
        self.assertEqual(late_res["weather"]["eligible_revisions"], [])
        self.assertTrue(all(r["reason"] == "receipt_after_cutoff" for r in late_res["weather"]["excluded_revisions"]))

        # Advancing cutoff past receipt makes the same cached records eligible.
        later_plan = _make_plan(cutoff_utc="2026-12-23T21:30:00Z", receipt_utc="2026-12-23T21:15:00Z")
        later_res = build_live_v4_request(later_plan, event_index=self.index, weather_cache=self.cache)
        self.assertEqual(later_res["status"], "ready")
        self.assertTrue(later_res["v4_inputs_ready"])
        self.assertEqual(len(later_res["weather"]["eligible_revisions"]), 2)

        # Expired snapshot at now_utc.
        expired_res = build_live_v4_request(
            later_plan,
            event_index=self.index,
            weather_cache=self.cache,
            now_utc="2026-12-31T00:00:00Z",
        )
        self.assertEqual(expired_res["status"], "expired")
        self.assertFalse(expired_res["v4_inputs_ready"])
        self.assertIn("snapshot_expired", {g["code"] for g in expired_res["gaps"]})

        # Simulation weather MUST NOT be accepted for a provider plan.
        sim_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(sim_tmp.cleanup)
        sim_cache = ProviderCachePolicy(
            Path(sim_tmp.name) / "sim.sqlite3",
            ceilings=BudgetCeilings(max_requests=16, max_bytes=1024 * 1024, max_cost_usd=0),
            now_fn=lambda: "2026-12-23T19:00:00Z",
        )
        for site_id in ("st-johns", "whitbourne"):
            _store_weather(sim_cache, footprint=site_id, revision="rev-sim", evidence_kind="simulation")
        sim_res = build_live_v4_request(plan, event_index=self.index, weather_cache=sim_cache)
        self.assertEqual(sim_res["status"], "unavailable")
        self.assertFalse(sim_res["v4_inputs_ready"])
        self.assertEqual(sim_res["weather"]["reason"], "simulation_disallowed_for_non_simulation_plan")

        # Mid-window expiry blocks readiness.
        exp_mid_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(exp_mid_tmp.cleanup)
        exp_mid_cache = ProviderCachePolicy(
            Path(exp_mid_tmp.name) / "mid.sqlite3",
            ceilings=BudgetCeilings(max_requests=16, max_bytes=1024 * 1024, max_cost_usd=0),
            now_fn=lambda: "2026-12-23T19:00:00Z",
        )
        for site_id in ("st-johns", "whitbourne"):
            _store_weather(exp_mid_cache, footprint=site_id, revision="rev-mid", expires_utc="2026-12-23T23:00:00Z")
        mid_res = build_live_v4_request(plan, event_index=self.index, weather_cache=exp_mid_cache)
        self.assertEqual(mid_res["status"], "unavailable")
        self.assertFalse(mid_res["v4_inputs_ready"])
        self.assertIn("weather_expires_before_interval_end", {g["code"] for g in mid_res["gaps"]})

        # Revoked provider blocked.
        self.cache.revoke_provider("weathernext-3", "test revocation", now_utc="2026-12-23T21:35:00Z")
        rev_res = build_live_v4_request(later_plan, event_index=self.index, weather_cache=self.cache)
        self.assertEqual(rev_res["status"], "unavailable")
        self.assertFalse(rev_res["v4_inputs_ready"])

    def test_late_and_expired_event_editions_and_unknown_evidence(self):
        self._populate_paired_weather()
        idx = EventIndex()
        idx.add_coverage(
            CoverageSpan(
                provider_id="test-ephemeris",
                categories=("planets",),
                start_utc="2026-12-23T00:00:00Z",
                end_utc="2026-12-25T00:00:00Z",
                site_ids=("st-johns", "whitbourne"),
                evidence_kind="provider",
                received_utc="2026-12-23T12:00:00Z",
                expires_utc="2026-12-30T00:00:00Z",
            )
        )
        idx.add_edition(
            EventEdition(
                event_id="jupiter-late-only",
                title="Late Jupiter edition",
                category="planets",
                provider_id="test-ephemeris",
                provider_edition="late-1",
                revision="r-late",
                release_utc="2026-12-23T20:00:00Z",
                received_utc="2026-12-23T21:30:00Z",
                valid_start_utc="2026-12-23T22:00:00Z",
                valid_end_utc="2026-12-24T00:00:00Z",
                expires_utc="2026-12-30T00:00:00Z",
                evidence_kind="provider",
                target_id="jupiter",
                site_ids=("st-johns", "whitbourne"),
            )
        )
        late_plan = _make_plan(event_id="jupiter-late-only", cutoff_utc=REPLAY_NEGATIVE_CUTOFF_UTC)
        res = build_live_v4_request(late_plan, event_index=idx, weather_cache=self.cache)
        self.assertEqual(res["status"], "unavailable")
        self.assertFalse(res["v4_inputs_ready"])
        self.assertEqual(res["event"]["reason"], "receipt_after_cutoff")
        self.assertEqual(res["event"]["late_excluded_count"], 1)

        # Plan with unknown evidence_kind refuses substitution.
        unknown_plan = _make_plan(evidence_kind="unknown", event_id="jupiter-live-2026-12-24")
        unk_res = build_live_v4_request(unknown_plan, event_index=self.index, weather_cache=self.cache)
        self.assertEqual(unk_res["status"], "unavailable")
        self.assertFalse(unk_res["v4_inputs_ready"])
        self.assertIn("event_evidence_unknown", {g["code"] for g in unk_res["gaps"]})

    def test_partial_site_coverage_and_unpaired_members_rejected(self):
        plan = _make_plan()
        # Only st-johns covered — must NOT borrow for whitbourne.
        _store_weather(self.cache, footprint="st-johns", member_id="member-00")
        one_site = build_live_v4_request(plan, event_index=self.index, weather_cache=self.cache)
        self.assertEqual(one_site["status"], "unavailable")
        self.assertFalse(one_site["v4_inputs_ready"])
        self.assertEqual(one_site["weather"]["reason"], "weather_site_coverage_missing")

        # Add whitbourne under a DIFFERENT member_id — member identity must stay preserved.
        _store_weather(self.cache, footprint="whitbourne", member_id="member-99")
        unpaired = build_live_v4_request(plan, event_index=self.index, weather_cache=self.cache)
        self.assertEqual(unpaired["status"], "unavailable")
        self.assertFalse(unpaired["v4_inputs_ready"])
        self.assertEqual(unpaired["weather"]["reason"], "no_paired_member_coverage")
        self.assertEqual(unpaired["weather"]["member_ids"], ["member-00", "member-99"])
        self.assertEqual(unpaired["weather"]["paired_member_ids"], [])

    def test_explicit_pinned_replay_739_separate_from_live_mode(self):
        replay_plan = _make_plan(
            plan_id="explicit-replay-739",
            plan_kind="pinned-replay",
            evidence_kind="retained",
            replay_ref=_make_replay_ref(),
        )
        replay_res = build_live_v4_request(replay_plan, event_index=None, weather_cache=None)
        self.assertEqual(replay_res["mode"], "pinned_replay")
        self.assertEqual(replay_res["status"], "ready")
        self.assertTrue(replay_res["v4_inputs_ready"])
        self.assertTrue(replay_res["replay_selected"])
        self.assertEqual(replay_res["replay_target"]["issue"], PINNED_REPLAY_ISSUE)
        self.assertEqual(replay_res["replay_target"]["endpoint"], PINNED_REPLAY_ENDPOINT)
        self.assertTrue(replay_res["replay_target"]["explicit_selection"])
        self.assertFalse(replay_res["demo_fallback_used"])
        self.assertEqual(replay_res["evidence_scope"], "explicit-pinned-replay-739")

        # Distinct trace_id compared to a live plan.
        live_res = build_live_v4_request(_make_plan(), event_index=None, weather_cache=None)
        self.assertNotEqual(replay_res["trace_id"], live_res["trace_id"])

        # Expired replay pin is marked expired.
        exp_replay_plan = _make_plan(
            plan_kind="pinned-replay",
            evidence_kind="retained",
            replay_ref=_make_replay_ref(expires_utc="2026-12-23T20:00:00Z"),
        )
        exp_replay = build_live_v4_request(exp_replay_plan, now_utc="2026-12-23T21:00:00Z")
        self.assertEqual(exp_replay["status"], "expired")
        self.assertFalse(exp_replay["v4_inputs_ready"])
        self.assertIn("replay_pin_expired", {g["code"] for g in exp_replay["gaps"]})

        # Implicit replay or wrong issue MUST fail.
        for bad_plan in (
            _make_plan(plan_kind="pinned-replay", replay_ref=None),
            _make_plan(plan_kind="pinned-replay", replay_ref=_make_replay_ref(explicit=False)),
            _make_plan(plan_kind="pinned-replay", replay_ref=_make_replay_ref(issue=999)),
            _make_plan(plan_kind="live", replay_ref=_make_replay_ref()),
            _make_plan(plan_kind="replay", replay_ref=_make_replay_ref()),
        ):
            with self.subTest(bad_plan=bad_plan["plan_kind"]):
                with self.assertRaises(LiveAdapterError):
                    build_live_v4_request(bad_plan)

    def test_rejects_private_coords_bad_schema_and_uncalibrated_claims(self):
        # Private coord in plan.
        bad_coord = _make_plan()
        bad_coord["observer"]["latitude"] = 47.56
        with self.assertRaises(LiveAdapterError) as ctx:
            build_live_v4_request(bad_coord)
        self.assertEqual(ctx.exception.code, "private_coordinates_forbidden")

        # Raw coord pair inside selector footprint.
        with self.assertRaises(LiveAdapterError) as ctx:
            resolve_live_request_payload(
                {
                    "plan": _make_plan(),
                    "weather_selectors": [
                        {
                            "provider_id": "weathernext-3",
                            "product_id": "cloud_cover",
                            "spatial_footprint": "47.56,-52.71",
                            "field": "total_cloud_cover",
                            "member_id": "member-00",
                            "revision": "r1",
                            "valid_start_utc": "2026-12-23T22:00:00Z",
                            "valid_end_utc": "2026-12-24T00:00:00Z",
                        }
                    ],
                },
                event_index=self.index,
                weather_cache=self.cache,
            )
        self.assertEqual(ctx.exception.code, "private_coordinates_forbidden")

        # Unknown schema version.
        bad_schema = _make_plan()
        bad_schema["schema_version"] = "avalon-observing-plan/v99"
        with self.assertRaises(LiveAdapterError) as ctx:
            build_live_v4_request(bad_schema)
        self.assertEqual(ctx.exception.code, "unsupported_schema_version")

        # Uncalibrated probability claim.
        with self.assertRaises(LiveAdapterError) as ctx:
            resolve_live_request_payload({"plan": _make_plan(), "trip_success_probability": 0.91})
        self.assertEqual(ctx.exception.code, "uncalibrated_probability_forbidden")

        # Silent fallback flag rejected.
        bad_fb = _make_plan()
        bad_fb["evidence_state"] = {"silent_fallback_permitted": True}
        with self.assertRaises(LiveAdapterError) as ctx:
            build_live_v4_request(bad_fb)
        self.assertEqual(ctx.exception.code, "silent_fallback_forbidden")

    def test_route_endpoints_and_trip_v4_coexistence(self):
        # Default app without provider_cache_policy MUST return explicit unavailable gap.
        bare_app = create_app()
        with TestClient(bare_app) as client:
            r_gap = client.post(ENDPOINT, json={"plan": _make_plan()})
            self.assertEqual(r_gap.status_code, 200, r_gap.text)
            self.assertEqual(r_gap.headers["cache-control"], "no-store")
            body = r_gap.json()
            self.assertEqual(body["status"], "unavailable")
            self.assertFalse(body["v4_inputs_ready"])
            self.assertFalse(body["demo_fallback_used"])
            self.assertIn("weather_cache_unavailable", {g["code"] for g in body["gaps"]})

            # Explicit #739 replay through new route succeeds and is labelled pinned_replay.
            replay_plan = _make_plan(
                plan_kind="pinned-replay",
                evidence_kind="retained",
                replay_ref=_make_replay_ref(),
            )
            r_rep = client.post(ENDPOINT, json={"plan": replay_plan})
            self.assertEqual(r_rep.status_code, 200, r_rep.text)
            self.assertEqual(r_rep.json()["mode"], "pinned_replay")
            self.assertTrue(r_rep.json()["replay_selected"])

            # Existing /avalon/trip-v4 replay route remains completely intact.
            r_old = client.post("/avalon/trip-v4", json=default_settings())
            self.assertEqual(r_old.status_code, 200, r_old.text)
            self.assertIn("opening", r_old.json())

        # App configured with EventIndex + ProviderCachePolicy resolves ready live request.
        keys = self._populate_paired_weather()
        app = create_app()
        app.state.event_index = self.index
        app.state.provider_cache_policy = self.cache
        with TestClient(app) as client:
            selectors = [
                {
                    "provider_id": k.provider_id,
                    "product_id": k.product_id,
                    "spatial_footprint": k.spatial_footprint,
                    "field": k.field,
                    "member_id": k.member_id,
                    "revision": k.revision,
                    "valid_start_utc": k.valid_start_utc,
                    "valid_end_utc": k.valid_end_utc,
                    "release_utc": k.release_utc,
                    "expected_evidence_kind": "provider",
                }
                for k in keys
            ]
            r_ok = client.post(ENDPOINT, json={"plan": _make_plan(), "weather_selectors": selectors})
            self.assertEqual(r_ok.status_code, 200, r_ok.text)
            data = r_ok.json()
            self.assertEqual(data["status"], "ready")
            self.assertTrue(data["v4_inputs_ready"])
            self.assertEqual(data["mode"], "live_plan")
            self.assertEqual(data["weather"]["paired_member_ids"], ["member-00", "member-01"])
            _assert_no_forbidden_keys(data)

            # Malformed / private / security checks.
            headers = {"content-type": "application/json"}
            self.assertEqual(
                client.post(ENDPOINT, content=b'{"plan":1,"plan":2}', headers=headers).status_code, 400
            )
            self.assertEqual(
                client.post(ENDPOINT, json={"plan": _make_plan(), "lat": 47.56}).status_code, 400
            )
            self.assertEqual(
                client.post(ENDPOINT, json={"plan": _make_plan(), "success_probability": 0.8}).status_code, 400
            )
            self.assertEqual(
                client.post(ENDPOINT + "?gps=fixture", json={"plan": _make_plan()}).status_code, 400
            )
            self.assertEqual(
                client.post(
                    ENDPOINT,
                    content=b"{}",
                    headers=headers | {"origin": "https://example.invalid"},
                ).status_code,
                403,
            )
            self.assertEqual(
                client.post(ENDPOINT, content=b"x" * 33000, headers=headers).status_code, 413
            )
            self.assertEqual(
                client.post(ENDPOINT, content=b"{}", headers={"content-type": "text/plain"}).status_code, 400
            )
