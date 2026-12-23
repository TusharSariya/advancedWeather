"""Regression tests for event-window weather check scheduling (M6.3.4 / #838)."""

from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from .hrdps_refresh import parse_cycle_manifest
from .observing_plan import build_observing_plan
from .provider_cache_policy import (
    FetchResult,
    PricingDeclaration,
    ProviderCachePolicy,
)
from .routes import register
from .weather_check_schedule import (
    SCHEDULE_SCHEMA_VERSION,
    ScheduleValidationError,
    compare_schedule_with_pinned_replay,
    compute_snapshot_age,
    evaluate_weather_check_schedule,
    format_duration_human,
    schedule_contract_summary,
    schedule_from_payload,
)
from .wn3_refresh import (
    CANONICAL_FIELD_UNITS,
    CandidateSite,
    MEMBERS,
    PROVIDER_ID as WN3_PROVIDER_ID,
    WN3EventWindow,
    bounded_wn3_ceilings,
    encode_slice_payload,
)


def _make_wn3_fetch(
    received_utc: str,
    *,
    expires_utc: str,
    calls: list[tuple[str, str, list[int]]] | None = None,
    evidence_kind: str = "simulation",
):
    """Build an offline injected WN3 slice fetch callback recording calls."""

    def _fetch(site: CandidateSite, field: str, window: WN3EventWindow) -> FetchResult:
        if calls is not None:
            calls.append((site.site_id, field, list(window.leads)))
        base_val = 0.25 if field.endswith("cloud_cover") else 275.0
        member_values = {
            m: [round(base_val + (m * 0.001), 6) for _ in window.valid_times_utc]
            for m in MEMBERS
        }
        payload = encode_slice_payload(
            site=site,
            field=field,
            units=CANONICAL_FIELD_UNITS[field],
            run_utc=window.run_utc,
            revision=window.run_utc.replace("-", "").replace(":", "").replace("Z", "Z"),
            valid_times_utc=window.valid_times_utc,
            member_values=member_values,
            evidence_kind=evidence_kind,
            release_utc=window.run_utc,
            readiness_utc=received_utc,
        )
        return FetchResult(
            payload=payload,
            received_utc=received_utc,
            release_utc=window.run_utc,
            expires_utc=expires_utc,
            actual_bytes=len(payload),
            actual_cost_usd=0,
            units=CANONICAL_FIELD_UNITS[field],
        )

    return _fetch


def _make_hrdps_manifest(
    init_utc: str,
    received_utc: str,
    expires_utc: str,
    *,
    leads: list[int] | None = None,
):
    lead_list = leads if leads is not None else list(range(0, 49))
    return parse_cycle_manifest(
        {
            "init_utc": init_utc,
            "release_utc": init_utc,
            "received_utc": received_utc,
            "expires_utc": expires_utc,
            "revision": init_utc.replace("-", "").replace(":", "")[:11] + "Z",
            "layers": {
                "cloud_total": lead_list,
                "cloud_low": lead_list,
                "cloud_mid": lead_list,
                "cloud_high": lead_list,
            },
        }
    )


def _make_hrdps_fetch(
    received_utc: str,
    *,
    expires_utc: str,
    calls: list[tuple[str, str, int]] | None = None,
    evidence_kind: str = "simulation",
):
    def _fetch(spec, manifest, lead: int) -> FetchResult:
        if calls is not None:
            calls.append((spec.layer_id, manifest.revision, lead))
        valid_utc = manifest.valid_utc_for_lead(lead)
        doc = {
            "schema_version": "avalon-hrdps-layer-record/v1",
            "provider_id": "eccc-hrdps",
            "product_id": manifest.product_id,
            "revision": manifest.revision,
            "init_utc": manifest.init_utc,
            "valid_utc": valid_utc,
            "lead_hours": lead,
            "layer_id": spec.layer_id,
            "variable_code": spec.variable_code,
            "level": spec.level,
            "units": spec.native_units,
            "value": 35.0,
            "spatial_footprint": "st-johns",
            "member_id": "deterministic",
            "evidence_kind": evidence_kind,
            "quality_flag": "ok",
        }
        raw = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return FetchResult(
            payload=raw,
            received_utc=received_utc,
            release_utc=manifest.init_utc,
            expires_utc=expires_utc,
            actual_bytes=len(raw),
            actual_cost_usd=0,
            units=spec.native_units,
        )

    return _fetch


def _exploding_fetch(*_args, **_kwargs):
    raise AssertionError("Network fetch MUST NOT be called in this state!")


def _sample_observing_plan(start_utc: str, end_utc: str, cutoff_utc: str, event_class: str = "eclipse"):
    return build_observing_plan(
        {
            "schema_version": "avalon-observing-plan/v1",
            "plan_id": "plan-distant-eclipse-test",
            "plan_kind": "upcoming",
            "replay_ref": None,
            "event": {
                "event_id": "solar-eclipse-2027-08-02",
                "event_class": event_class,
                "target_id": "sun",
                "evidence_kind": "simulation",
                "provider": {
                    "source_id": "synthetic-ephemeris",
                    "edition": "test-v1",
                    "release_utc": "2026-12-01T00:00:00Z",
                    "receipt_utc": "2026-12-01T01:00:00Z",
                    "expires_utc": "2028-01-01T00:00:00Z",
                    "content_sha256": None,
                },
            },
            "observer": {
                "origin_ref": {
                    "kind": "public-site",
                    "id": "st-johns",
                    "label": "St. John's",
                    "private_coordinates_redacted": True,
                },
                "candidate_site_ids": ["st-johns", "whitbourne"],
                "map_pin_ref": None,
                "display_timezone": "America/St_Johns",
            },
            "observing_mode": {
                "method": "visual",
                "timing_mode": "continuous",
                "minimum_continuous_seconds": 300,
                "scheduled_exposure_seconds": None,
                "band": "visible",
                "path_models": ["stationary"],
            },
            "interval": {
                "start_utc": start_utc,
                "end_utc": end_utc,
                "display_timezone": "America/St_Johns",
            },
            "decision_cutoff": {
                "cutoff_utc": cutoff_utc,
                "as_of_utc": cutoff_utc,
                "expires_utc": "2028-01-01T00:00:00Z",
            },
            "constraints": {
                "setup_minutes": 10,
                "pack_up_minutes": 10,
                "cooldown_minutes": 0,
                "max_outbound_drive_seconds": 3600,
                "preferred_round_trip_drive_hours": 1.0,
                "return_deadline_utc": None,
                "darkness_preference": "any",
                "min_horizon_clearance_deg": 5,
                "switch_hurdle": 0.05,
                "prices": None,
                "legacy_sensitivity": {
                    "strictness": 1.0,
                    "goal_minutes": 10,
                    "delay_weight": 0.1,
                },
            },
        }
    )


class TestWeatherCheckSchedule(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "cache.sqlite"
        self.policy = ProviderCachePolicy(
            self.db_path,
            ceilings=bounded_wn3_ceilings(max_requests=64, max_bytes=16 * 1024 * 1024, max_cost_usd=0),
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_distant_eclipse_triggers_no_weather_download(self) -> None:
        # 2027-08-02 total solar eclipse checked on 2026-12-23T21:00:00Z (months away).
        res = evaluate_weather_check_schedule(
            event_id="eclipse-2027-08-02",
            event_class="eclipse",
            valid_start_utc="2027-08-02T09:00:00Z",
            valid_end_utc="2027-08-02T12:00:00Z",
            now_utc="2026-12-23T21:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            policy=self.policy,
            wn3_fetch=_exploding_fetch,
            hrdps_fetch=_exploding_fetch,
            ovation_fetch=_exploding_fetch,
        )
        self.assertEqual(res["schema_version"], SCHEDULE_SCHEMA_VERSION)
        self.assertEqual(res["state"], "distant")
        self.assertFalse(res["download_permitted"])
        self.assertEqual(res["totals"]["network_attempts"], 0)
        self.assertEqual(res["totals"]["network_fetches"], 0)
        self.assertFalse(res["invented_weather"])
        self.assertFalse(res["silent_fallback_permitted"])
        self.assertEqual(res["probability_claim_status"], "uncalibrated-withheld")
        self.assertEqual(res["evidence_kind"], "unknown")
        # OVATION is excluded for non-aurora events.
        self.assertEqual(set(res["providers"].keys()), {"wn3", "hrdps"})

        # Exact entry times in UTC and America/St_Johns (NDT -02:30 in July 2027).
        wn3 = res["providers"]["wn3"]
        hrdps = res["providers"]["hrdps"]
        self.assertEqual(wn3["coverage_state"], "distant")
        self.assertFalse(wn3["download_permitted"])
        self.assertEqual(wn3["next_useful_check_utc"], "2027-07-18T09:00:00Z")
        self.assertEqual(wn3["next_useful_check_local"]["zone"], "NDT")
        self.assertEqual(wn3["next_useful_check_local"]["offset"], "-02:30")
        self.assertEqual(wn3["next_useful_check_local"]["iso"], "2027-07-18T06:30:00-02:30")

        self.assertEqual(hrdps["coverage_state"], "distant")
        self.assertFalse(hrdps["download_permitted"])
        self.assertEqual(hrdps["next_useful_check_utc"], "2027-07-31T09:00:00Z")
        self.assertEqual(hrdps["next_useful_check_local"]["zone"], "NDT")
        self.assertEqual(hrdps["next_useful_check_local"]["iso"], "2027-07-31T06:30:00-02:30")
        self.assertEqual(
            hrdps["next_check_detail"]["release_latency_status"],
            "estimated_from_cycle_cadence_not_sla",
        )

        # Overall earliest useful check is WN3 at -15d.
        self.assertEqual(res["next_useful_check_provider"], "wn3")
        self.assertEqual(res["next_useful_check_utc"], "2027-07-18T09:00:00Z")
        self.assertEqual(
            [row["alias"] for row in res["provider_entry_schedule"]],
            ["wn3", "hrdps"],
        )

        # Also check 2026-08-12 eclipse checked 2026-01-15 (NST -03:30 at check time).
        res_2026 = evaluate_weather_check_schedule(
            event_id="eclipse-2026-08-12",
            event_class="eclipse",
            valid_start_utc="2026-08-12T17:00:00Z",
            valid_end_utc="2026-08-12T19:00:00Z",
            now_utc="2026-01-15T12:00:00Z",
            policy=self.policy,
            wn3_fetch=_exploding_fetch,
            hrdps_fetch=_exploding_fetch,
        )
        self.assertEqual(res_2026["state"], "distant")
        self.assertEqual(res_2026["now_local"]["zone"], "NST")
        self.assertEqual(res_2026["now_local"]["offset"], "-03:30")
        self.assertEqual(res_2026["providers"]["wn3"]["next_useful_check_utc"], "2026-07-28T17:00:00Z")
        self.assertEqual(res_2026["providers"]["hrdps"]["next_useful_check_utc"], "2026-08-10T17:00:00Z")
        self.assertEqual(res_2026["totals"]["network_fetches"], 0)

    def test_entering_range_enables_bounded_refresh_and_cache_reuse(self) -> None:
        event_start = "2027-01-03T18:00:00Z"
        event_end = "2027-01-03T19:00:00Z"

        # Step 1: 30 days out -> distant, 0 downloads.
        r_distant = evaluate_weather_check_schedule(
            event_id="jan-target",
            event_class="deep_sky",
            valid_start_utc=event_start,
            valid_end_utc=event_end,
            now_utc="2026-12-04T18:00:00Z",
            policy=self.policy,
            wn3_fetch=_exploding_fetch,
            hrdps_fetch=_exploding_fetch,
        )
        self.assertEqual(r_distant["state"], "distant")
        self.assertFalse(r_distant["download_permitted"])
        self.assertEqual(r_distant["totals"]["network_fetches"], 0)

        # Step 2: 10 days out -> WN3 in range, HRDPS still distant -> overall overlapping.
        wn3_calls: list[tuple[str, str, list[int]]] = []
        now_10d = "2026-12-24T18:00:00Z"
        r_wn3 = evaluate_weather_check_schedule(
            event_id="jan-target",
            event_class="deep_sky",
            valid_start_utc=event_start,
            valid_end_utc=event_end,
            now_utc=now_10d,
            decision_cutoff_utc=now_10d,
            policy=self.policy,
            wn3_run_utc="2026-12-24T18:00:00Z",
            wn3_revision="20261224T18Z",
            wn3_expires_utc="2026-12-26T18:00:00Z",
            wn3_fetch=_make_wn3_fetch(now_10d, expires_utc="2026-12-26T18:00:00Z", calls=wn3_calls),
            hrdps_fetch=_exploding_fetch,
            evidence_kind="simulation",
        )
        self.assertEqual(r_wn3["state"], "overlapping")
        self.assertTrue(r_wn3["download_permitted"])
        self.assertEqual(r_wn3["providers"]["wn3"]["coverage_state"], "in_range")
        self.assertEqual(r_wn3["providers"]["wn3"]["network_fetches"], 2)  # st-johns + whitbourne
        self.assertEqual(len(wn3_calls), 2)
        self.assertEqual(r_wn3["providers"]["hrdps"]["coverage_state"], "distant")
        self.assertFalse(r_wn3["providers"]["hrdps"]["download_permitted"])
        self.assertEqual(r_wn3["providers"]["hrdps"]["network_fetches"], 0)
        self.assertEqual(r_wn3["next_useful_check_provider"], "hrdps")
        self.assertEqual(r_wn3["next_useful_check_utc"], "2027-01-01T18:00:00Z")

        # Step 3: Repeat call at same timestamp -> reuses SQLite cache with 0 fetches.
        r_wn3_repeat = evaluate_weather_check_schedule(
            event_id="jan-target",
            event_class="deep_sky",
            valid_start_utc=event_start,
            valid_end_utc=event_end,
            now_utc=now_10d,
            decision_cutoff_utc=now_10d,
            policy=self.policy,
            wn3_run_utc="2026-12-24T18:00:00Z",
            wn3_revision="20261224T18Z",
            wn3_expires_utc="2026-12-26T18:00:00Z",
            wn3_fetch=_exploding_fetch,
            hrdps_fetch=_exploding_fetch,
            evidence_kind="simulation",
        )
        self.assertEqual(r_wn3_repeat["providers"]["wn3"]["network_fetches"], 0)
        self.assertGreaterEqual(r_wn3_repeat["providers"]["wn3"]["cache_hits"], 2)

        # Step 4: 24h out -> BOTH WN3 and HRDPS in range -> bounded HRDPS refresh.
        hrdps_calls: list[tuple[str, str, int]] = []
        now_24h = "2027-01-02T18:00:00Z"
        manifest = _make_hrdps_manifest(
            "2027-01-02T12:00:00Z",
            "2027-01-02T15:00:00Z",
            "2027-01-04T18:00:00Z",
        )
        r_both = evaluate_weather_check_schedule(
            event_id="jan-target",
            event_class="deep_sky",
            valid_start_utc=event_start,
            valid_end_utc=event_end,
            now_utc=now_24h,
            decision_cutoff_utc=now_24h,
            policy=self.policy,
            wn3_run_utc="2027-01-02T18:00:00Z",
            wn3_revision="20270102T18Z",
            wn3_expires_utc="2027-01-04T18:00:00Z",
            wn3_fetch=_make_wn3_fetch(now_24h, expires_utc="2027-01-04T18:00:00Z"),
            hrdps_manifests=[manifest],
            hrdps_fetch=_make_hrdps_fetch(now_24h, expires_utc="2027-01-04T18:00:00Z", calls=hrdps_calls),
            evidence_kind="simulation",
        )
        self.assertEqual(r_both["state"], "in_range")
        self.assertEqual(r_both["providers"]["wn3"]["network_fetches"], 2)
        self.assertGreater(r_both["providers"]["hrdps"]["network_fetches"], 0)
        self.assertGreater(len(hrdps_calls), 0)

        # Repeat HRDPS+WN3 call -> 0 fetches.
        r_both_repeat = evaluate_weather_check_schedule(
            event_id="jan-target",
            event_class="deep_sky",
            valid_start_utc=event_start,
            valid_end_utc=event_end,
            now_utc=now_24h,
            decision_cutoff_utc=now_24h,
            policy=self.policy,
            wn3_run_utc="2027-01-02T18:00:00Z",
            wn3_revision="20270102T18Z",
            wn3_expires_utc="2027-01-04T18:00:00Z",
            wn3_fetch=_exploding_fetch,
            hrdps_manifests=[manifest],
            hrdps_fetch=_exploding_fetch,
            evidence_kind="simulation",
        )
        self.assertEqual(r_both_repeat["totals"]["network_fetches"], 0)
        self.assertGreater(r_both_repeat["totals"]["cache_hits"], 0)

    def test_partial_horizon_overlap_refreshes_only_covered_hours(self) -> None:
        wn3_calls: list[tuple[str, str, list[int]]] = []
        run_utc = "2026-12-22T18:00:00Z"
        # Horizon end is 2027-01-06T18:00:00Z (lead 360). Window spans 359..362.
        res = evaluate_weather_check_schedule(
            event_id="boundary-window",
            event_class="deep_sky",
            valid_start_utc="2027-01-06T17:00:00Z",
            valid_end_utc="2027-01-06T20:00:00Z",
            now_utc=run_utc,
            decision_cutoff_utc=run_utc,
            policy=self.policy,
            wn3_run_utc=run_utc,
            wn3_revision="20261222T18Z",
            wn3_expires_utc="2026-12-29T18:00:00Z",
            wn3_fetch=_make_wn3_fetch(run_utc, expires_utc="2026-12-29T18:00:00Z", calls=wn3_calls),
            hrdps_fetch=_exploding_fetch,
            evidence_kind="simulation",
        )
        self.assertEqual(res["state"], "overlapping")
        wn3 = res["providers"]["wn3"]
        self.assertEqual(wn3["coverage_state"], "overlapping")
        self.assertEqual(wn3["covered_start_utc"], "2027-01-06T17:00:00Z")
        self.assertEqual(wn3["covered_end_utc"], "2027-01-06T18:00:00Z")
        self.assertEqual(wn3["uncovered_tail_start_utc"], "2027-01-06T18:00:00Z")
        self.assertEqual(wn3["uncovered_tail_end_utc"], "2027-01-06T20:00:00Z")
        self.assertIsNotNone(wn3["next_useful_check_utc"])
        # Confirm spy fetch only ever asked for covered leads [359, 360].
        self.assertEqual(len(wn3_calls), 2)
        for _site, _field, leads in wn3_calls:
            self.assertEqual(leads, [359, 360])
        # HRDPS stays distant with 0 fetches.
        self.assertEqual(res["providers"]["hrdps"]["coverage_state"], "distant")
        self.assertEqual(res["providers"]["hrdps"]["network_fetches"], 0)

    def test_offline_replay_shows_snapshot_age_and_missing_stays_unavailable(self) -> None:
        # Seed WN3 cache at 2026-12-23T18:00:00Z (no HRDPS cached).
        seed_time = "2026-12-23T18:00:00Z"
        evaluate_weather_check_schedule(
            event_id="replay-check",
            event_class="deep_sky",
            valid_start_utc="2026-12-24T01:00:00Z",
            valid_end_utc="2026-12-24T02:00:00Z",
            now_utc=seed_time,
            decision_cutoff_utc=seed_time,
            policy=self.policy,
            wn3_run_utc=seed_time,
            wn3_revision="20261223T18Z",
            wn3_expires_utc="2026-12-24T18:00:00Z",
            wn3_fetch=_make_wn3_fetch(seed_time, expires_utc="2026-12-24T18:00:00Z"),
            evidence_kind="simulation",
        )

        # Offline check 3h 15m 30s later (11730s).
        check_time = "2026-12-23T21:15:30Z"
        offline_res = evaluate_weather_check_schedule(
            event_id="replay-check",
            event_class="deep_sky",
            valid_start_utc="2026-12-24T01:00:00Z",
            valid_end_utc="2026-12-24T02:00:00Z",
            now_utc=check_time,
            decision_cutoff_utc=check_time,
            offline=True,
            policy=self.policy,
            wn3_fetch=_exploding_fetch,
            hrdps_fetch=_exploding_fetch,
        )
        self.assertEqual(offline_res["state"], "offline")
        self.assertTrue(offline_res["offline"])
        self.assertFalse(offline_res["download_permitted"])
        self.assertEqual(offline_res["totals"]["network_attempts"], 0)
        self.assertEqual(offline_res["totals"]["network_fetches"], 0)

        wn3 = offline_res["providers"]["wn3"]
        self.assertEqual(wn3["state"], "offline_cached")
        self.assertEqual(wn3["freshness_status"], "current")
        age = wn3["snapshot_age"]
        self.assertIsNotNone(age)
        self.assertEqual(age["age_seconds"], 11730.0)
        self.assertEqual(age["age_human"], "3h 15m")
        self.assertEqual(age["received_utc"], seed_time)
        self.assertEqual(age["received_local"]["zone"], "NST")
        self.assertEqual(age["received_local"]["offset"], "-03:30")
        self.assertEqual(age["received_local"]["iso"], "2026-12-23T14:30:00-03:30")
        self.assertEqual(age["expires_utc"], "2026-12-24T18:00:00Z")
        self.assertFalse(age["expired"])
        self.assertFalse(age["stale"])

        # Missing HRDPS cache entry offline stays explicitly unavailable.
        hrdps = offline_res["providers"]["hrdps"]
        self.assertEqual(hrdps["state"], "unavailable")
        self.assertEqual(hrdps["freshness_status"], "unavailable")
        self.assertEqual(hrdps["reason"], "missing")
        self.assertIsNone(hrdps["snapshot_age"])

    def test_stale_expired_late_cutoff_and_horizon_freeze(self) -> None:
        seed_time = "2026-12-23T12:00:00Z"
        exp_time = "2026-12-23T20:00:00Z"
        evaluate_weather_check_schedule(
            event_id="freshness-test",
            event_class="deep_sky",
            valid_start_utc="2026-12-24T01:00:00Z",
            valid_end_utc="2026-12-24T02:00:00Z",
            now_utc=seed_time,
            decision_cutoff_utc=seed_time,
            policy=self.policy,
            wn3_run_utc=seed_time,
            wn3_revision="20261223T12Z",
            wn3_expires_utc=exp_time,
            wn3_fetch=_make_wn3_fetch(seed_time, expires_utc=exp_time),
            evidence_kind="simulation",
        )

        # 1. Stale by age threshold (6h elapsed > 4h stale_after_seconds, before 8h expiry).
        r_stale = evaluate_weather_check_schedule(
            event_id="freshness-test",
            event_class="deep_sky",
            valid_start_utc="2026-12-24T01:00:00Z",
            valid_end_utc="2026-12-24T02:00:00Z",
            now_utc="2026-12-23T18:00:00Z",
            decision_cutoff_utc="2026-12-23T18:00:00Z",
            policy=self.policy,
            stale_after_seconds={"wn3": 4 * 3600},
        )
        self.assertEqual(r_stale["state"], "stale")
        self.assertIn("wn3", r_stale["stale_providers"])
        self.assertEqual(r_stale["providers"]["wn3"]["freshness_status"], "stale")
        self.assertTrue(r_stale["providers"]["wn3"]["snapshot_age"]["stale"])
        self.assertFalse(r_stale["providers"]["wn3"]["snapshot_age"]["expired"])
        self.assertEqual(r_stale["providers"]["wn3"]["next_useful_check_utc"], "2026-12-23T18:00:00Z")

        # 2. Expired offline (at 21:00Z > 20:00Z expiry): age still surfaced explicitly.
        r_expired = evaluate_weather_check_schedule(
            event_id="freshness-test",
            event_class="deep_sky",
            valid_start_utc="2026-12-24T01:00:00Z",
            valid_end_utc="2026-12-24T02:00:00Z",
            now_utc="2026-12-23T21:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            offline=True,
            policy=self.policy,
            wn3_fetch=_exploding_fetch,
        )
        self.assertEqual(r_expired["state"], "offline")
        self.assertIn("wn3", r_expired["expired_providers"])
        self.assertEqual(r_expired["providers"]["wn3"]["freshness_status"], "expired")
        self.assertTrue(r_expired["providers"]["wn3"]["snapshot_age"]["expired"])
        self.assertEqual(r_expired["providers"]["wn3"]["snapshot_age"]["age_human"], "9h")
        self.assertEqual(r_expired["totals"]["network_fetches"], 0)

        # 3. Late receipt excluded under ADR 0001 (cutoff 11:00Z < receipt 12:00Z).
        r_late = evaluate_weather_check_schedule(
            event_id="freshness-test",
            event_class="deep_sky",
            valid_start_utc="2026-12-24T01:00:00Z",
            valid_end_utc="2026-12-24T02:00:00Z",
            now_utc="2026-12-23T21:00:00Z",
            decision_cutoff_utc="2026-12-23T11:00:00Z",
            offline=True,
            policy=self.policy,
            wn3_fetch=_exploding_fetch,
        )
        self.assertEqual(r_late["providers"]["wn3"]["freshness_status"], "unavailable")
        self.assertEqual(r_late["providers"]["wn3"]["reason"], "receipt_after_cutoff")
        self.assertGreaterEqual(r_late["providers"]["wn3"]["late_excluded_count"], 1)
        self.assertIsNone(r_late["providers"]["wn3"]["snapshot_age"])

        # 4. Horizon freeze at earlier cutoff: event 2027-01-10 checked with now=2027-01-05
        #    but cutoff=2026-12-01 (40d prior) stays distant!
        r_frozen = evaluate_weather_check_schedule(
            event_id="freeze-test",
            event_class="eclipse",
            valid_start_utc="2027-01-10T12:00:00Z",
            valid_end_utc="2027-01-10T14:00:00Z",
            now_utc="2027-01-05T12:00:00Z",
            decision_cutoff_utc="2026-12-01T12:00:00Z",
            policy=self.policy,
            wn3_fetch=_exploding_fetch,
            hrdps_fetch=_exploding_fetch,
        )
        self.assertEqual(r_frozen["state"], "distant")
        self.assertEqual(r_frozen["horizon_anchor_utc"], "2026-12-01T12:00:00Z")
        self.assertFalse(r_frozen["download_permitted"])
        self.assertEqual(r_frozen["totals"]["network_fetches"], 0)

    def test_aurora_ovation_horizon_and_refresh(self) -> None:
        # 2h before aurora window: wn3 & hrdps in_range, ovation distant (enters at -30m).
        r_early = evaluate_weather_check_schedule(
            event_id="aurora-2026-12-24",
            event_class="aurora",
            valid_start_utc="2026-12-24T03:00:00Z",
            valid_end_utc="2026-12-24T05:00:00Z",
            now_utc="2026-12-24T01:00:00Z",
            policy=self.policy,
            ovation_fetch=_exploding_fetch,
        )
        self.assertEqual(set(r_early["providers"].keys()), {"wn3", "hrdps", "ovation"})
        self.assertEqual(r_early["state"], "overlapping")
        self.assertEqual(r_early["providers"]["ovation"]["coverage_state"], "distant")
        self.assertEqual(r_early["providers"]["ovation"]["next_useful_check_utc"], "2026-12-24T02:30:00Z")

        # 15m before aurora window: ovation enters range and fetches once through policy.
        ov_calls = 0

        def _ov_fetch() -> FetchResult:
            nonlocal ov_calls
            ov_calls += 1
            raw = b'{"evidence":"simulation","intensity":42}'
            return FetchResult(
                payload=raw,
                received_utc="2026-12-24T02:45:00Z",
                expires_utc="2026-12-24T03:15:00Z",
                actual_bytes=len(raw),
                actual_cost_usd=0,
                units="index_0_100",
            )

        # 15m before a 2h aurora window: ovation overlaps [03:00Z, 03:15Z] and fetches once.
        r_near = evaluate_weather_check_schedule(
            event_id="aurora-2026-12-24",
            event_class="aurora",
            valid_start_utc="2026-12-24T03:00:00Z",
            valid_end_utc="2026-12-24T05:00:00Z",
            now_utc="2026-12-24T02:45:00Z",
            policy=self.policy,
            ovation_fetch=_ov_fetch,
            evidence_kind="simulation",
        )
        self.assertEqual(r_near["providers"]["ovation"]["coverage_state"], "overlapping")
        self.assertEqual(r_near["providers"]["ovation"]["covered_start_utc"], "2026-12-24T03:00:00Z")
        self.assertEqual(r_near["providers"]["ovation"]["covered_end_utc"], "2026-12-24T03:15:00Z")
        self.assertEqual(r_near["providers"]["ovation"]["uncovered_tail_start_utc"], "2026-12-24T03:15:00Z")
        self.assertEqual(r_near["providers"]["ovation"]["network_fetches"], 1)
        self.assertEqual(ov_calls, 1)

        # Repeat call reuses cache (0 fetches).
        r_near_repeat = evaluate_weather_check_schedule(
            event_id="aurora-2026-12-24",
            event_class="aurora",
            valid_start_utc="2026-12-24T03:00:00Z",
            valid_end_utc="2026-12-24T05:00:00Z",
            now_utc="2026-12-24T02:45:00Z",
            policy=self.policy,
            ovation_fetch=_exploding_fetch,
            evidence_kind="simulation",
        )
        self.assertEqual(r_near_repeat["providers"]["ovation"]["network_fetches"], 0)
        self.assertEqual(r_near_repeat["providers"]["ovation"]["cache_hits"], 1)

        # Short 15m aurora window completely inside OVATION 30m horizon -> in_range.
        r_short = evaluate_weather_check_schedule(
            event_id="aurora-short",
            event_class="aurora",
            valid_start_utc="2026-12-24T03:00:00Z",
            valid_end_utc="2026-12-24T03:10:00Z",
            now_utc="2026-12-24T02:45:00Z",
            policy=self.policy,
            ovation_fetch=_ov_fetch,
            evidence_kind="simulation",
        )
        self.assertEqual(r_short["providers"]["ovation"]["coverage_state"], "in_range")
        self.assertEqual(r_short["providers"]["ovation"]["network_fetches"], 1)

    def test_budget_revocation_and_past_window_guards(self) -> None:
        # Exceeding M6 $20 cap rejected immediately.
        with self.assertRaises(ScheduleValidationError) as ctx:
            evaluate_weather_check_schedule(
                valid_start_utc="2026-12-24T01:00:00Z",
                valid_end_utc="2026-12-24T02:00:00Z",
                now_utc="2026-12-23T21:00:00Z",
                max_cost_usd=Decimal("25"),
            )
        self.assertEqual(ctx.exception.code, "cost_ceiling_exceeds_m6_cap")

        # Priced WN3 transfer under $0 default rejected pre-network with 0 fetches.
        r_budget = evaluate_weather_check_schedule(
            valid_start_utc="2026-12-24T01:00:00Z",
            valid_end_utc="2026-12-24T02:00:00Z",
            now_utc="2026-12-23T21:00:00Z",
            policy=self.policy,
            wn3_run_utc="2026-12-23T18:00:00Z",
            wn3_pricing=PricingDeclaration(
                pricing_model="priced",
                unit_rate_usd="0.50",
                estimated_cost_usd="0.50",
                pricing_evidence="test priced fixture",
            ),
            wn3_fetch=_exploding_fetch,
        )
        self.assertEqual(r_budget["providers"]["wn3"]["refresh_skipped_reason"], "cost_limit_exceeded")
        self.assertEqual(r_budget["providers"]["wn3"]["network_fetches"], 0)

        # Revoked provider reports rights_revoked with zero silent fallback.
        self.policy.revoke_provider(WN3_PROVIDER_ID, "test revocation", now_utc="2026-12-23T21:00:00Z")
        r_rev = evaluate_weather_check_schedule(
            valid_start_utc="2026-12-24T01:00:00Z",
            valid_end_utc="2026-12-24T02:00:00Z",
            now_utc="2026-12-23T21:00:00Z",
            policy=self.policy,
            wn3_fetch=_exploding_fetch,
        )
        self.assertEqual(r_rev["providers"]["wn3"]["state"], "unavailable")
        self.assertEqual(r_rev["providers"]["wn3"]["network_fetches"], 0)

        # Past window -> past_window, download_permitted=False.
        r_past = evaluate_weather_check_schedule(
            valid_start_utc="2026-12-20T01:00:00Z",
            valid_end_utc="2026-12-20T03:00:00Z",
            now_utc="2026-12-23T21:00:00Z",
            wn3_fetch=_exploding_fetch,
            hrdps_fetch=_exploding_fetch,
        )
        self.assertEqual(r_past["state"], "past_window")
        self.assertFalse(r_past["download_permitted"])
        self.assertEqual(r_past["totals"]["network_fetches"], 0)

    def test_validation_privacy_helpers_and_pinned_comparison(self) -> None:
        self.assertEqual(format_duration_human(0), "0s")
        self.assertEqual(format_duration_human(45), "45s")
        self.assertEqual(format_duration_human(754), "12m 34s")
        self.assertEqual(format_duration_human(3 * 86400 + 4 * 3600 + 120), "3d 4h 2m")

        # Clock conflict flagged explicitly.
        conflict = compute_snapshot_age(
            "2026-12-23T22:00:00Z",
            "2026-12-24T22:00:00Z",
            "2026-12-23T21:00:00Z",
        )
        self.assertTrue(conflict["clock_conflict"])
        self.assertEqual(conflict["freshness_status"], "unverified")

        # Naive timestamp rejected.
        with self.assertRaises(ScheduleValidationError):
            schedule_from_payload(
                {
                    "valid_start_utc": "2027-08-02T09:00:00",
                    "valid_end_utc": "2027-08-02T12:00:00Z",
                    "now_utc": "2026-12-23T21:00:00Z",
                }
            )

        # Ambiguous DST fall-back wall time rejected without offset.
        with self.assertRaises(ScheduleValidationError):
            schedule_from_payload(
                {
                    "local_start_wall": "2026-11-01T01:30:00",
                    "valid_end_utc": "2026-11-01T06:00:00Z",
                    "now_utc": "2026-10-30T12:00:00Z",
                }
            )

        # Private coordinate keys and bare pairs rejected.
        with self.assertRaises(ScheduleValidationError) as ctx1:
            schedule_from_payload(
                {
                    "valid_start_utc": "2027-08-02T09:00:00Z",
                    "valid_end_utc": "2027-08-02T12:00:00Z",
                    "lat": 47.56,
                }
            )
        self.assertEqual(ctx1.exception.code, "private_coordinates_forbidden")

        with self.assertRaises(ScheduleValidationError) as ctx2:
            schedule_from_payload(
                {
                    "valid_start_utc": "2027-08-02T09:00:00Z",
                    "valid_end_utc": "2027-08-02T12:00:00Z",
                    "site_ids": ["47.5615,-52.7126"],
                }
            )
        self.assertEqual(ctx2.exception.code, "private_coordinates_forbidden")

        # Valid observing plan envelope parsed cleanly.
        plan = _sample_observing_plan(
            "2027-08-02T09:00:00Z", "2027-08-02T12:00:00Z", "2026-12-23T21:00:00Z"
        )
        res = schedule_from_payload(
            {"plan": plan, "now_utc": "2026-12-23T21:00:00Z"},
            wn3_fetch=_exploding_fetch,
            hrdps_fetch=_exploding_fetch,
        )
        self.assertEqual(res["state"], "distant")
        self.assertEqual(res["plan_id"], plan["plan_id"])
        self.assertEqual(res["plan_revision"], plan["revision"])
        self.assertEqual(res["event_id"], "solar-eclipse-2027-08-02")

        cmp_summary = compare_schedule_with_pinned_replay(res)
        self.assertTrue(cmp_summary["differs_from_pinned_replay"])
        self.assertFalse(cmp_summary["pinned_replay_supports_distant_zero_fetch"])
        self.assertFalse(cmp_summary["silent_fallback_permitted"])

        contract = schedule_contract_summary()
        self.assertEqual(contract["schema_version"], SCHEDULE_SCHEMA_VERSION)
        self.assertIn("wn3", contract["providers"])
        self.assertIn("hrdps", contract["providers"])
        self.assertIn("ovation", contract["providers"])

    def test_http_route_check_schedule(self) -> None:
        app = FastAPI()
        register(app)
        app.state.provider_cache_policy = self.policy
        client = TestClient(app)

        # Seed one WN3 record for offline replay route test.
        seed_time = "2026-12-23T19:00:00Z"
        evaluate_weather_check_schedule(
            event_id="route-offline-test",
            event_class="deep_sky",
            valid_start_utc="2026-12-24T01:00:00Z",
            valid_end_utc="2026-12-24T02:00:00Z",
            now_utc=seed_time,
            decision_cutoff_utc=seed_time,
            policy=self.policy,
            wn3_run_utc="2026-12-23T18:00:00Z",
            wn3_revision="20261223T18Z",
            wn3_expires_utc="2026-12-24T19:00:00Z",
            wn3_fetch=_make_wn3_fetch(seed_time, expires_utc="2026-12-24T19:00:00Z"),
            evidence_kind="simulation",
        )

        # 200 distant eclipse.
        resp = client.post(
            "/avalon/weather/check-schedule",
            json={
                "event_id": "eclipse-2027-08-02",
                "event_class": "eclipse",
                "valid_start_utc": "2027-08-02T09:00:00Z",
                "valid_end_utc": "2027-08-02T12:00:00Z",
                "now_utc": "2026-12-23T21:00:00Z",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers["cache-control"], "no-store")
        body = resp.json()
        self.assertEqual(body["state"], "distant")
        self.assertFalse(body["download_permitted"])
        self.assertEqual(body["totals"]["network_fetches"], 0)
        self.assertEqual(body["next_useful_check_utc"], "2027-07-18T09:00:00Z")

        # 200 offline replay shows snapshot age.
        resp_off = client.post(
            "/avalon/weather/check-schedule",
            json={
                "event_id": "route-offline-test",
                "event_class": "deep_sky",
                "valid_start_utc": "2026-12-24T01:00:00Z",
                "valid_end_utc": "2026-12-24T02:00:00Z",
                "now_utc": "2026-12-23T21:00:00Z",
                "offline": True,
            },
        )
        self.assertEqual(resp_off.status_code, 200)
        off_body = resp_off.json()
        self.assertEqual(off_body["state"], "offline")
        self.assertEqual(off_body["providers"]["wn3"]["snapshot_age"]["age_seconds"], 7200.0)
        self.assertEqual(off_body["providers"]["wn3"]["snapshot_age"]["age_human"], "2h")
        self.assertEqual(off_body["providers"]["hrdps"]["state"], "unavailable")

        # 400 invalid timestamp (naive).
        resp_naive = client.post(
            "/avalon/weather/check-schedule",
            json={
                "valid_start_utc": "2027-08-02T09:00:00",
                "valid_end_utc": "2027-08-02T12:00:00Z",
                "now_utc": "2026-12-23T21:00:00Z",
            },
        )
        self.assertEqual(resp_naive.status_code, 400)

        # 400 private coordinates.
        resp_priv = client.post(
            "/avalon/weather/check-schedule",
            json={
                "valid_start_utc": "2027-08-02T09:00:00Z",
                "valid_end_utc": "2027-08-02T12:00:00Z",
                "lat": 47.56,
            },
        )
        self.assertEqual(resp_priv.status_code, 400)
        self.assertEqual(resp_priv.json()["code"], "private_coordinates_forbidden")

        # 400 duplicate JSON keys.
        resp_dup = client.post(
            "/avalon/weather/check-schedule",
            content=b'{"offline": true, "offline": false}',
            headers={"content-type": "application/json"},
        )
        self.assertEqual(resp_dup.status_code, 400)

        # 403 cross-origin.
        resp_cors = client.post(
            "/avalon/weather/check-schedule",
            json={
                "valid_start_utc": "2027-08-02T09:00:00Z",
                "valid_end_utc": "2027-08-02T12:00:00Z",
                "now_utc": "2026-12-23T21:00:00Z",
            },
            headers={"origin": "https://evil.example"},
        )
        self.assertEqual(resp_cors.status_code, 403)


if __name__ == "__main__":
    unittest.main()
