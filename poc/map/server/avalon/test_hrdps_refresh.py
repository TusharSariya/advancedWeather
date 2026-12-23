"""Offline regression tests for M6.3.3 ECCC HRDPS cycle-manifest & layer refresh."""

from __future__ import annotations

import json
import math
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from poc.map.server.app import create_app

from poc.map.server.avalon.hrdps_refresh import (
    DEFAULT_HRDPS_PRICING,
    DEFAULT_HRDPS_RIGHTS,
    HRDPS_ATTRIBUTION,
    HRDPS_LAYERS,
    HRDPS_LICENCE,
    HRDPS_MEMBER_ID,
    HRDPS_PROVIDER_ID,
    HRDPS_SCHEMA_VERSION,
    HRDPSValidationError,
    compute_precip_step,
    hrdps_contract_summary,
    hrdps_next_useful_check,
    intersecting_hourly_instants,
    make_layer_record_bytes,
    normalize_wind_sample,
    parse_cycle_manifest,
    refresh_hrdps_for_window,
)
from poc.map.server.avalon.provider_cache_policy import (
    BudgetCeilings,
    FetchResult,
    PolicyError,
    ProviderCachePolicy,
    TransferRejectedError,
)


ST_JOHNS = "avalon-stjohns"
WHITBOURNE = "avalon-whitbourne"


def _make_manifest(
    init_utc: str,
    received_utc: str,
    expires_utc: str,
    layers: dict[str, list[int]],
    *,
    release_utc: str | None = None,
    revision: str | None = None,
    lead_metadata: dict | None = None,
) -> dict:
    doc = {
        "init_utc": init_utc,
        "release_utc": release_utc,
        "received_utc": received_utc,
        "expires_utc": expires_utc,
        "layers": layers,
    }
    if revision is not None:
        doc["revision"] = revision
    if lead_metadata is not None:
        doc["lead_metadata"] = lead_metadata
    return doc


def _stub_fetcher(values_by_rev_layer_lead: dict, received_utc: str, *, default_val: float = 10.0):
    calls: list[tuple[str, str, int]] = []

    def fetch(spec, manifest, lead):
        calls.append((manifest.revision, spec.layer_id, lead))
        key = (manifest.revision, spec.layer_id, lead)
        raw_entry = values_by_rev_layer_lead.get(key, {})
        if isinstance(raw_entry, Exception):
            raise raw_entry
        if isinstance(raw_entry, FetchResult):
            return raw_entry
        val = raw_entry.get("value", default_val)
        units = raw_entry.get("units", spec.native_units)
        valid_utc = manifest.valid_utc_for_lead(lead)
        payload = make_layer_record_bytes(
            layer_id=spec.layer_id,
            init_utc=manifest.init_utc,
            valid_utc=valid_utc,
            spatial_footprint=raw_entry.get("spatial_footprint", ST_JOHNS),
            value=val,
            units=units,
            accum_start_utc=raw_entry.get("accum_start_utc"),
            accum_end_utc=raw_entry.get("accum_end_utc"),
            evidence_kind=raw_entry.get("evidence_kind", "simulation"),
            quality_flag=raw_entry.get("quality_flag", "valid"),
        )
        return FetchResult(
            payload=payload,
            received_utc=raw_entry.get("received_utc", received_utc),
            release_utc=raw_entry.get("release_utc", manifest.release_utc),
            expires_utc=raw_entry.get("expires_utc", manifest.expires_utc),
            actual_bytes=len(payload),
            actual_cost_usd=0,
            units=spec.native_units,
        )

    return fetch, calls


class HRDPSRefreshTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "hrdps-policy.sqlite"
        self.policy = ProviderCachePolicy(
            self.db_path,
            ceilings=BudgetCeilings(max_requests=256, max_bytes=256 * 1024 * 1024, max_cost_usd=0),
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_manifest_validation_positive_and_negative(self) -> None:
        valid = parse_cycle_manifest(
            _make_manifest(
                "2026-12-23T12:00:00Z",
                "2026-12-23T15:10:00Z",
                "2026-12-26T15:10:00Z",
                {"cloud_total": list(range(0, 49)), "precipitation": [0, 1, 2]},
                release_utc="2026-12-23T15:00:00Z",
            )
        )
        self.assertEqual(valid.final_published_lead("cloud_total"), 48)
        self.assertEqual(valid.final_published_lead("precipitation"), 2)
        self.assertIsNone(valid.final_published_lead("cloud_low"))

        bad_cases = [
            # Non-cycle init hour (03Z)
            _make_manifest("2026-12-23T03:00:00Z", "2026-12-23T06:00:00Z", "2026-12-25T06:00:00Z", {"cloud_total": [1]}),
            # Release after receipt
            _make_manifest(
                "2026-12-23T12:00:00Z",
                "2026-12-23T15:00:00Z",
                "2026-12-25T15:00:00Z",
                {"cloud_total": [1]},
                release_utc="2026-12-23T15:01:00Z",
            ),
            # Expires before receipt
            _make_manifest("2026-12-23T12:00:00Z", "2026-12-23T15:00:00Z", "2026-12-23T14:59:00Z", {"cloud_total": [1]}),
            # Lead beyond PT48H
            _make_manifest("2026-12-23T12:00:00Z", "2026-12-23T15:00:00Z", "2026-12-25T15:00:00Z", {"cloud_total": [49]}),
            # Negative lead
            _make_manifest("2026-12-23T12:00:00Z", "2026-12-23T15:00:00Z", "2026-12-25T15:00:00Z", {"cloud_total": [-1]}),
            # Duplicate lead
            _make_manifest("2026-12-23T12:00:00Z", "2026-12-23T15:00:00Z", "2026-12-25T15:00:00Z", {"cloud_total": [1, 1]}),
            # Bool lead
            _make_manifest("2026-12-23T12:00:00Z", "2026-12-23T15:00:00Z", "2026-12-25T15:00:00Z", {"cloud_total": [True]}),
            # Unknown layer
            _make_manifest("2026-12-23T12:00:00Z", "2026-12-23T15:00:00Z", "2026-12-25T15:00:00Z", {"visibility_fog": [1]}),
            # Forbidden private coordinate key in lead_metadata
            _make_manifest(
                "2026-12-23T12:00:00Z",
                "2026-12-23T15:00:00Z",
                "2026-12-25T15:00:00Z",
                {"cloud_total": [1]},
                lead_metadata={"cloud_total": {1: {"lat": 47.56, "lon": -52.71}}},
            ),
        ]
        for case in bad_cases:
            with self.assertRaises((HRDPSValidationError, PolicyError)):
                parse_cycle_manifest(case)

    def test_final_published_lead_48_available_and_lead_49_out_of_coverage(self) -> None:
        manifest = parse_cycle_manifest(
            _make_manifest(
                "2026-12-23T12:00:00Z",
                "2026-12-23T15:10:00Z",
                "2026-12-27T15:10:00Z",
                {"cloud_total": list(range(0, 49))},
                release_utc="2026-12-23T15:00:00Z",
            )
        )
        fetch, calls = _stub_fetcher(
            {("20261223T12Z", "cloud_total", 48): {"value": 62.5}},
            received_utc="2026-12-23T15:11:00Z",
        )
        with patch("socket.socket", side_effect=AssertionError("unexpected network")):
            report = refresh_hrdps_for_window(
                self.policy,
                [manifest],
                spatial_footprint=ST_JOHNS,
                window_start_utc="2026-12-25T12:00:00Z",  # lead 48
                window_end_utc="2026-12-25T13:00:00Z",    # lead 49 (out of coverage!)
                layers=["cloud_total"],
                fetch_layer=fetch,
                now_utc="2026-12-23T16:00:00Z",
                decision_cutoff_utc="2026-12-23T16:00:00Z",
                evidence_kind="simulation",
            )

        self.assertEqual(calls, [("20261223T12Z", "cloud_total", 48)])
        slots = report["layers"]["cloud_total"]
        self.assertEqual(len(slots), 2)

        # Lead 48: available with full provenance & St. John's display
        lead48 = slots[0]
        self.assertEqual(lead48["status"], "available")
        self.assertEqual(lead48["lead_hours"], 48)
        self.assertEqual(lead48["value"], 62.5)
        self.assertEqual(lead48["units"], "%")
        self.assertEqual(lead48["member_id"], HRDPS_MEMBER_ID)
        self.assertEqual(lead48["init_utc"], "2026-12-23T12:00:00Z")
        self.assertEqual(lead48["release_utc"], "2026-12-23T15:00:00Z")
        self.assertEqual(lead48["received_utc"], "2026-12-23T15:11:00Z")
        self.assertEqual(lead48["valid_utc"], "2026-12-25T12:00:00Z")
        self.assertEqual(lead48["valid_local"]["zone"], "NST")
        self.assertEqual(lead48["valid_local"]["offset"], "-03:30")

        # Lead 49: explicitly out-of-coverage, NEVER clamped to lead 48
        lead49 = slots[1]
        self.assertEqual(lead49["status"], "unavailable")
        self.assertEqual(lead49["reason"], "beyond_final_published_lead")
        self.assertIsNone(lead49["value"])
        self.assertEqual(lead49["valid_utc"], "2026-12-25T13:00:00Z")
        nxt = lead49["next_useful_check"]
        self.assertEqual(nxt["next_expected_cycle_init_utc"], "2026-12-23T18:00:00Z")
        self.assertEqual(nxt["next_expected_cycle_release_utc"], "2026-12-23T21:00:00Z")
        self.assertEqual(nxt["next_expected_cycle_release_local"]["zone"], "NST")
        self.assertEqual(nxt["next_expected_cycle_release_local"]["iso"], "2026-12-23T17:30:00-03:30")
        self.assertEqual(nxt["release_latency_status"], "estimated_from_cycle_cadence_not_sla")
        self.assertEqual(len(report["out_of_coverage_slots"]), 1)
        self.assertFalse(report["silent_fallback_permitted"])
        self.assertEqual(report["probability_claim_status"], "uncalibrated-withheld")

        # Distant event horizon check (beyond 48h from now, zero invented weather)
        far = hrdps_next_useful_check("2027-01-10T01:30:00Z", "2026-12-23T21:00:00Z")
        self.assertEqual(far["status"], "beyond_horizon")
        self.assertEqual(far["next_check_utc"], "2027-01-08T01:30:00Z")
        self.assertEqual(far["next_check_local"]["iso"], "2027-01-07T22:00:00-03:30")
        self.assertFalse(far["silent_fallback_permitted"])

    def test_cycle_rollover_partial_newer_cycle_and_adr0001_cutoff(self) -> None:
        older_06z = parse_cycle_manifest(
            _make_manifest(
                "2026-12-23T06:00:00Z",
                "2026-12-23T09:10:00Z",
                "2026-12-27T09:10:00Z",
                {"cloud_total": list(range(0, 49))},
                release_utc="2026-12-23T09:00:00Z",
                revision="20261223T06Z",
            )
        )
        # Newer 12Z cycle only published through lead 18 (valid up to 2026-12-24T06:00:00Z)
        # and received at 21:05Z (after the 21:00Z historical cutoff!)
        newer_12z = parse_cycle_manifest(
            _make_manifest(
                "2026-12-23T12:00:00Z",
                "2026-12-23T21:05:00Z",
                "2026-12-27T21:05:00Z",
                {"cloud_total": list(range(0, 19))},
                release_utc="2026-12-23T21:00:00Z",
                revision="20261223T12Z",
            )
        )
        fetch, _ = _stub_fetcher(
            {
                ("20261223T12Z", "cloud_total", 17): {"value": 25.0, "received_utc": "2026-12-23T21:06:00Z", "spatial_footprint": WHITBOURNE},
                ("20261223T12Z", "cloud_total", 18): {"value": 30.0, "received_utc": "2026-12-23T21:06:00Z", "spatial_footprint": WHITBOURNE},
                ("20261223T06Z", "cloud_total", 23): {"value": 80.0, "received_utc": "2026-12-23T09:15:00Z", "spatial_footprint": WHITBOURNE},
                ("20261223T06Z", "cloud_total", 24): {"value": 85.0, "received_utc": "2026-12-23T09:15:00Z", "spatial_footprint": WHITBOURNE},
                ("20261223T06Z", "cloud_total", 25): {"value": 90.0, "received_utc": "2026-12-23T09:15:00Z", "spatial_footprint": WHITBOURNE},
                ("20261223T06Z", "cloud_total", 26): {"value": 95.0, "received_utc": "2026-12-23T09:15:00Z", "spatial_footprint": WHITBOURNE},
            },
            received_utc="2026-12-23T21:06:00Z",
        )

        # Case A: Cutoff at 2026-12-23T21:00:00Z excludes newer 12Z manifest completely (ADR 0001)
        at_cutoff = refresh_hrdps_for_window(
            self.policy,
            [older_06z, newer_12z],
            spatial_footprint=WHITBOURNE,
            window_start_utc="2026-12-24T05:00:00Z",
            window_end_utc="2026-12-24T08:00:00Z",
            layers=["cloud_total"],
            fetch_layer=fetch,
            now_utc="2026-12-23T21:10:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            evidence_kind="simulation",
        )
        self.assertEqual(len(at_cutoff["excluded_cycles"]), 1)
        self.assertEqual(at_cutoff["excluded_cycles"][0]["revision"], "20261223T12Z")
        self.assertEqual(at_cutoff["excluded_cycles"][0]["reason"], "receipt_after_cutoff")
        self.assertEqual([s["revision"] for s in at_cutoff["layers"]["cloud_total"]], ["20261223T06Z"] * 4)
        self.assertEqual([s["value"] for s in at_cutoff["layers"]["cloud_total"]], [80.0, 85.0, 90.0, 95.0])
        self.assertEqual(at_cutoff["summary"]["rollover_slots"], 0)

        # Case B: Cutoff at 2026-12-23T21:10:00Z admits 12Z for leads 17-18 and rolls over to 06Z for 07Z & 08Z
        after_cutoff = refresh_hrdps_for_window(
            self.policy,
            [older_06z, newer_12z],
            spatial_footprint=WHITBOURNE,
            window_start_utc="2026-12-24T05:00:00Z",
            window_end_utc="2026-12-24T08:00:00Z",
            layers=["cloud_total"],
            fetch_layer=fetch,
            now_utc="2026-12-23T21:10:00Z",
            decision_cutoff_utc="2026-12-23T21:10:00Z",
            evidence_kind="simulation",
        )
        self.assertEqual(after_cutoff["excluded_cycles"], [])
        slots = after_cutoff["layers"]["cloud_total"]
        self.assertEqual(
            [(s["revision"], s["lead_hours"], s["value"], s["rollover_used"]) for s in slots],
            [
                ("20261223T12Z", 17, 25.0, False),
                ("20261223T12Z", 18, 30.0, False),
                ("20261223T06Z", 25, 90.0, True),
                ("20261223T06Z", 26, 95.0, True),
            ],
        )
        self.assertEqual(after_cutoff["summary"]["rollover_slots"], 2)
        self.assertEqual(len(after_cutoff["rollover_events"]), 2)
        # Leads 25 and 26 from 06Z were already cached during Case A -> 0 extra fetches for them!
        self.assertEqual(after_cutoff["summary"]["cache_hits"], 2)
        self.assertEqual(after_cutoff["summary"]["network_fetches"], 2)
        self.assertEqual(
            after_cutoff["rollover_events"][0]["skipped_newer_cycles"][0]["reason"],
            "lead_not_published_in_cycle",
        )

    def test_late_per_lead_receipt_excluded_at_cutoff(self) -> None:
        manifest = parse_cycle_manifest(
            _make_manifest(
                "2026-12-23T12:00:00Z",
                "2026-12-23T15:00:00Z",
                "2026-12-26T15:00:00Z",
                {"temperature": [9]},
                release_utc="2026-12-23T14:50:00Z",
            )
        )
        # Lead 9 itself arrives at 21:05Z (after the 21:00Z decision cutoff)
        fetch, _ = _stub_fetcher(
            {("20261223T12Z", "temperature", 9): {"value": 274.15, "received_utc": "2026-12-23T21:05:00Z"}},
            received_utc="2026-12-23T21:05:00Z",
        )
        early = refresh_hrdps_for_window(
            self.policy,
            [manifest],
            spatial_footprint=ST_JOHNS,
            window_start_utc="2026-12-23T21:00:00Z",
            window_end_utc="2026-12-23T21:00:00Z",
            layers=["temperature"],
            fetch_layer=fetch,
            now_utc="2026-12-23T21:06:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
            evidence_kind="simulation",
        )
        slot = early["layers"]["temperature"][0]
        self.assertEqual(slot["status"], "unavailable")
        self.assertEqual(slot["reason"], "receipt_after_cutoff")
        self.assertIsNone(slot["value"])

        # At a later cutoff (21:10Z) the same cached record becomes available with 0 new fetches
        later = refresh_hrdps_for_window(
            self.policy,
            [manifest],
            spatial_footprint=ST_JOHNS,
            window_start_utc="2026-12-23T21:00:00Z",
            window_end_utc="2026-12-23T21:00:00Z",
            layers=["temperature"],
            fetch_layer=fetch,
            now_utc="2026-12-23T21:10:00Z",
            decision_cutoff_utc="2026-12-23T21:10:00Z",
            evidence_kind="simulation",
        )
        slot2 = later["layers"]["temperature"][0]
        self.assertEqual(slot2["status"], "available")
        self.assertEqual(slot2["from_cache"], True)
        self.assertEqual(slot2["network_fetches"], 0)
        self.assertAlmostEqual(slot2["value"], 274.15)
        self.assertEqual(slot2["units"], "K")
        self.assertAlmostEqual(slot2["derived_value_c"], 1.0)

    def test_precipitation_accumulation_bounds_and_negative_rate_guard(self) -> None:
        base_prev = {
            "init_utc": "2026-12-23T00:00:00Z",
            "accum_start_utc": "2026-12-23T00:00:00Z",
            "accum_end_utc": "2026-12-23T05:00:00Z",
            "spatial_footprint": ST_JOHNS,
            "units": "kg m**-2",
            "value": 5.0,
        }
        base_curr = {
            **base_prev,
            "accum_end_utc": "2026-12-23T06:00:00Z",
            "value": 7.5,
        }
        # Positive step
        ok = compute_precip_step(base_curr, base_prev)
        self.assertEqual(ok["status"], "available")
        self.assertAlmostEqual(ok["step_mm"], 2.5)
        self.assertAlmostEqual(ok["rate_mm_per_hour"], 2.5)
        self.assertEqual(ok["step_start_utc"], "2026-12-23T05:00:00Z")
        self.assertEqual(ok["step_end_utc"], "2026-12-23T06:00:00Z")
        self.assertEqual(ok["native_units"], "kg m**-2")
        self.assertEqual(ok["derived_units"], "mm/h")

        # Zero precipitation (valid monotonic equality)
        zero = compute_precip_step({**base_curr, "value": 5.0}, base_prev)
        self.assertEqual(zero["status"], "available")
        self.assertEqual(zero["step_mm"], 0.0)
        self.assertEqual(zero["rate_mm_per_hour"], 0.0)

        # Negative / reset / missing / mismatched cases MUST yield unavailable & NEVER negative rate
        cases = [
            ("missing_prior_accumulation", base_curr, None),
            ("missing_current_accumulation", None, base_prev),
            ("non_monotonic_accumulation_reset", {**base_curr, "value": 1.2}, base_prev),
            ("missing_accumulation_value", {**base_curr, "value": None}, base_prev),
            ("missing_accumulation_value", base_curr, {**base_prev, "value": None}),
            ("negative_accumulation_value", base_curr, {**base_prev, "value": -0.5}),
            ("invalid_accumulation_value", {**base_curr, "value": float("nan")}, base_prev),
            ("invalid_accumulation_value", {**base_curr, "value": float("inf")}, base_prev),
            (
                "accumulation_baseline_mismatch",
                {**base_curr, "accum_start_utc": "2026-12-23T03:00:00Z"},
                base_prev,
            ),
            ("unsupported_units", {**base_curr, "units": "mm"}, base_prev),
            ("zero_or_reversed_interval", {**base_curr, "accum_end_utc": "2026-12-23T05:00:00Z"}, base_prev),
        ]
        for expected_reason, curr, prev in cases:
            with self.subTest(reason=expected_reason):
                res = compute_precip_step(curr, prev)
                self.assertEqual(res["status"], "unavailable")
                self.assertEqual(res["reason"], expected_reason)
                self.assertIsNone(res["step_mm"])
                self.assertIsNone(res["rate_mm_per_hour"])

        # End-to-end refresh with valid step, reset step, and missing prior lead
        manifest = parse_cycle_manifest(
            _make_manifest(
                "2026-12-23T00:00:00Z",
                "2026-12-23T03:10:00Z",
                "2026-12-26T03:10:00Z",
                {"precipitation": [0, 1, 2, 3, 5]},  # note lead 4 missing -> lead 5 has missing prior!
                release_utc="2026-12-23T03:00:00Z",
            )
        )
        fetch, _ = _stub_fetcher(
            {
                ("20261223T00Z", "precipitation", 0): {"value": 0.0},
                ("20261223T00Z", "precipitation", 1): {"value": 1.5},
                ("20261223T00Z", "precipitation", 2): {"value": 4.0},
                ("20261223T00Z", "precipitation", 3): {"value": 0.8},  # reset/decreasing!
                ("20261223T00Z", "precipitation", 5): {"value": 6.0},
            },
            received_utc="2026-12-23T03:15:00Z",
        )
        report = refresh_hrdps_for_window(
            self.policy,
            [manifest],
            spatial_footprint=ST_JOHNS,
            window_start_utc="2026-12-23T00:00:00Z",
            window_end_utc="2026-12-23T05:00:00Z",
            layers=["precipitation"],
            fetch_layer=fetch,
            now_utc="2026-12-23T04:00:00Z",
            evidence_kind="simulation",
        )
        p_slots = report["layers"]["precipitation"]
        # Lead 0: zero-duration interval
        self.assertEqual(p_slots[0]["step"]["reason"], "zero_duration_interval")
        self.assertIsNone(p_slots[0]["step"]["rate_mm_per_hour"])
        # Lead 1: 0.0 -> 1.5 = 1.5 mm/h
        self.assertEqual(p_slots[1]["status"], "available")
        self.assertAlmostEqual(p_slots[1]["step"]["rate_mm_per_hour"], 1.5)
        self.assertEqual(p_slots[1]["accum_start_utc"], "2026-12-23T00:00:00Z")
        self.assertEqual(p_slots[1]["accum_end_utc"], "2026-12-23T01:00:00Z")
        # Lead 2: 1.5 -> 4.0 = 2.5 mm/h
        self.assertEqual(p_slots[2]["status"], "available")
        self.assertAlmostEqual(p_slots[2]["step"]["rate_mm_per_hour"], 2.5)
        # Lead 3: 4.0 -> 0.8 reset -> UNAVAILABLE, NEVER negative!
        self.assertEqual(p_slots[3]["status"], "unavailable")
        self.assertEqual(p_slots[3]["reason"], "non_monotonic_accumulation_reset")
        self.assertIsNone(p_slots[3]["step"]["rate_mm_per_hour"])
        # Lead 4: not published
        self.assertEqual(p_slots[4]["status"], "unavailable")
        self.assertEqual(p_slots[4]["reason"], "lead_not_published")
        # Lead 5: missing prior accumulation (lead 4 absent)
        self.assertEqual(p_slots[5]["status"], "unavailable")
        self.assertEqual(p_slots[5]["reason"], "missing_prior_accumulation")
        self.assertIsNone(p_slots[5]["step"]["rate_mm_per_hour"])

    def test_wind_uv_and_speed_direction_preservation_and_mismatch_guard(self) -> None:
        # Native U/V
        uv = normalize_wind_sample(u_ms=10.0, v_ms=0.0)
        self.assertEqual(uv["status"], "available")
        self.assertEqual(uv["component_source"], "native_uv")
        self.assertEqual(uv["u_ms"], 10.0)
        self.assertEqual(uv["v_ms"], 0.0)
        self.assertAlmostEqual(uv["speed_ms"], 10.0)
        self.assertAlmostEqual(uv["direction_deg"], 270.0)

        north = normalize_wind_sample(u_ms=0.0, v_ms=-5.0)
        self.assertAlmostEqual(north["speed_ms"], 5.0)
        self.assertAlmostEqual(north["direction_deg"], 0.0)

        # Speed + direction (legacy HRDPS WIND/WDIR)
        sd = normalize_wind_sample(speed_ms=10.0, direction_deg=270.0)
        self.assertEqual(sd["status"], "available")
        self.assertEqual(sd["component_source"], "native_speed_direction")
        self.assertAlmostEqual(sd["u_ms"], 10.0)
        self.assertAlmostEqual(sd["v_ms"], 0.0)

        # Partial missing direction
        partial = normalize_wind_sample(speed_ms=6.0, direction_deg=None)
        self.assertEqual(partial["status"], "partial")
        self.assertEqual(partial["speed_ms"], 6.0)
        self.assertIsNone(partial["u_ms"])
        self.assertIsNone(partial["v_ms"])

        # Cross-cycle vector mismatch guard in refresh_hrdps_for_window
        older = parse_cycle_manifest(
            _make_manifest(
                "2026-12-23T06:00:00Z",
                "2026-12-23T09:00:00Z",
                "2026-12-26T09:00:00Z",
                {"wind_u": [12], "wind_v": [12]},
                revision="20261223T06Z",
            )
        )
        newer_partial_wind = parse_cycle_manifest(
            _make_manifest(
                "2026-12-23T12:00:00Z",
                "2026-12-23T15:00:00Z",
                "2026-12-26T15:00:00Z",
                {"wind_u": [6]},  # wind_v missing in newer cycle!
                revision="20261223T12Z",
            )
        )
        fetch, _ = _stub_fetcher(
            {
                ("20261223T12Z", "wind_u", 6): {"value": 8.0},
                ("20261223T06Z", "wind_v", 12): {"value": -4.0},
            },
            received_utc="2026-12-23T15:10:00Z",
        )
        report = refresh_hrdps_for_window(
            self.policy,
            [older, newer_partial_wind],
            spatial_footprint=ST_JOHNS,
            window_start_utc="2026-12-23T18:00:00Z",
            window_end_utc="2026-12-23T18:00:00Z",
            layers=["wind"],
            fetch_layer=fetch,
            now_utc="2026-12-23T16:00:00Z",
            evidence_kind="simulation",
        )
        vec = report["wind_vectors"][0]
        self.assertEqual(vec["status"], "unavailable")
        self.assertEqual(vec["reason"], "wind_component_cycle_mismatch")
        self.assertIsNone(vec["speed_ms"])

        # Auto-select speed_direction when manifest only has WIND/WDIR (pinned M5 format)
        legacy_manifest = parse_cycle_manifest(
            _make_manifest(
                "2026-12-22T18:00:00Z",
                "2026-12-22T23:30:00Z",
                "2026-12-29T23:30:00Z",
                {"cloud_total": [24], "wind_speed": [24], "wind_dir": [24], "temperature": [24], "humidity_rh": [24]},
                revision="20261222T18Z",
            )
        )
        fetch_legacy, _ = _stub_fetcher(
            {
                ("20261222T18Z", "cloud_total", 24): {"value": 98.975},
                ("20261222T18Z", "wind_speed", 24): {"value": 10.0},
                ("20261222T18Z", "wind_dir", 24): {"value": 270.0},
                ("20261222T18Z", "temperature", 24): {"value": 275.15},
                ("20261222T18Z", "humidity_rh", 24): {"value": 88.0},
            },
            received_utc="2026-12-22T23:32:00Z",
        )
        leg = refresh_hrdps_for_window(
            self.policy,
            [legacy_manifest],
            spatial_footprint=ST_JOHNS,
            window_start_utc="2026-12-23T18:00:00Z",
            window_end_utc="2026-12-23T18:00:00Z",
            layers=["cloud", "wind", "temperature", "humidity"],
            fetch_layer=fetch_legacy,
            now_utc="2026-12-23T00:00:00Z",
            evidence_kind="retained",
        )
        self.assertEqual(leg["wind_representation"], "speed_direction")
        self.assertAlmostEqual(leg["layers"]["cloud_total"][0]["value"], 98.975)
        self.assertEqual(leg["layers"]["cloud_low"][0]["status"], "unavailable")
        self.assertEqual(leg["layers"]["cloud_low"][0]["reason"], "lead_not_published")
        self.assertEqual(leg["layers"]["humidity_dewpoint"][0]["status"], "unavailable")
        self.assertEqual(leg["layers"]["humidity_rh"][0]["units"], "%")
        self.assertEqual(leg["layers"]["temperature"][0]["units"], "K")
        self.assertAlmostEqual(leg["wind_vectors"][0]["u_ms"], 10.0)
        self.assertAlmostEqual(leg["wind_vectors"][0]["v_ms"], 0.0)

    def test_all_layers_window_scoping_and_cache_reuse(self) -> None:
        manifest = parse_cycle_manifest(
            _make_manifest(
                "2026-12-23T12:00:00Z",
                "2026-12-23T15:10:00Z",
                "2026-12-27T15:10:00Z",
                {lid: list(range(0, 20)) for lid in HRDPS_LAYERS},
                release_utc="2026-12-23T15:00:00Z",
            )
        )
        # Verify sub-hour window [01:30Z, 02:00Z] selects only 01Z & 02Z (leads 13 & 14)
        self.assertEqual(
            intersecting_hourly_instants("2026-12-24T01:30:00Z", "2026-12-24T02:00:00Z"),
            ("2026-12-24T01:00:00Z", "2026-12-24T02:00:00Z"),
        )
        values = {
            ("20261223T12Z", "precipitation", 12): {"value": 1.0},
            ("20261223T12Z", "precipitation", 13): {"value": 2.2},
            ("20261223T12Z", "precipitation", 14): {"value": 3.0},
            ("20261223T12Z", "cloud_total", 13): {"value": 40.0},
            ("20261223T12Z", "cloud_low", 13): {"value": 15.0},
            ("20261223T12Z", "cloud_mid", 13): {"value": 20.0},
            ("20261223T12Z", "cloud_high", 13): {"value": 35.0},
            ("20261223T12Z", "wind_u", 13): {"value": 4.0},
            ("20261223T12Z", "wind_v", 13): {"value": 3.0},
            ("20261223T12Z", "temperature", 13): {"value": 270.15},
            ("20261223T12Z", "humidity_rh", 13): {"value": 78.0},
            ("20261223T12Z", "humidity_dewpoint", 13): {"value": 266.15},
        }
        fetch, calls = _stub_fetcher(values, received_utc="2026-12-23T15:15:00Z")
        first = refresh_hrdps_for_window(
            self.policy,
            [manifest],
            spatial_footprint=ST_JOHNS,
            window_start_utc="2026-12-24T01:30:00Z",
            window_end_utc="2026-12-24T02:00:00Z",
            fetch_layer=fetch,
            now_utc="2026-12-23T16:00:00Z",
            evidence_kind="simulation",
        )
        # Only leads 13, 14 (plus APCP lead 12 for hourly step) were requested — zero others!
        fetched_leads = {lead for _, _, lead in calls}
        self.assertEqual(fetched_leads, {12, 13, 14})
        self.assertEqual(first["wind_representation"], "uv")
        self.assertEqual(first["summary"]["unavailable_slots"], 0)
        self.assertAlmostEqual(first["wind_vectors"][0]["speed_ms"], 5.0)
        self.assertAlmostEqual(first["layers"]["precipitation"][0]["step"]["step_mm"], 1.2)
        self.assertAlmostEqual(first["layers"]["precipitation"][1]["step"]["step_mm"], 0.8)
        self.assertEqual(first["rights"]["licence"], HRDPS_LICENCE)
        self.assertEqual(first["rights"]["attribution"], HRDPS_ATTRIBUTION)
        self.assertEqual(first["pricing"]["pricing_model"], "free_public")
        ledger = self.policy.ledger_summary()
        self.assertEqual(ledger["used"]["cost_microusd"], 0)

        # Second identical call hits SQLite cache with ZERO network fetches!
        calls_before = len(calls)
        second = refresh_hrdps_for_window(
            self.policy,
            [manifest],
            spatial_footprint=ST_JOHNS,
            window_start_utc="2026-12-24T01:30:00Z",
            window_end_utc="2026-12-24T02:00:00Z",
            fetch_layer=fetch,
            now_utc="2026-12-23T16:05:00Z",
            evidence_kind="simulation",
        )
        self.assertEqual(len(calls), calls_before)
        self.assertEqual(second["summary"]["network_fetches"], 0)
        self.assertGreater(second["summary"]["cache_hits"], 0)

    def test_missing_stale_expired_invalid_and_revoked_no_silent_fallback(self) -> None:
        # Expired manifest
        expired_manifest = parse_cycle_manifest(
            _make_manifest(
                "2026-12-22T00:00:00Z",
                "2026-12-22T03:00:00Z",
                "2026-12-23T03:00:00Z",
                {"cloud_total": [10]},
            )
        )
        fetch, calls = _stub_fetcher({}, received_utc="2026-12-22T03:05:00Z")
        exp = refresh_hrdps_for_window(
            self.policy,
            [expired_manifest],
            spatial_footprint=ST_JOHNS,
            window_start_utc="2026-12-22T10:00:00Z",
            window_end_utc="2026-12-22T10:00:00Z",
            layers=["cloud_total"],
            fetch_layer=fetch,
            now_utc="2026-12-23T21:00:00Z",
        )
        self.assertEqual(calls, [])
        self.assertEqual(exp["excluded_cycles"][0]["reason"], "manifest_expired")
        self.assertEqual(exp["layers"]["cloud_total"][0]["status"], "unavailable")
        self.assertEqual(exp["layers"]["cloud_total"][0]["reason"], "no_eligible_cycle")
        self.assertEqual(exp["evidence_kind"], "unknown")

        # Invalid payload cases: wrong units, out-of-range %, quarantined flag, malformed JSON
        manifest = parse_cycle_manifest(
            _make_manifest(
                "2026-12-23T12:00:00Z",
                "2026-12-23T15:00:00Z",
                "2026-12-26T15:00:00Z",
                {"cloud_total": [1, 2, 3, 4], "temperature": [1]},
            )
        )
        bad_fetch, _ = _stub_fetcher(
            {
                ("20261223T12Z", "cloud_total", 1): {"value": 105.0},
                ("20261223T12Z", "cloud_total", 2): {"value": 50.0, "quality_flag": "quarantined"},
                ("20261223T12Z", "cloud_total", 3): FetchResult(
                    payload=b"{not-json",
                    received_utc="2026-12-23T15:05:00Z",
                    expires_utc="2026-12-26T15:00:00Z",
                    units="%",
                ),
                ("20261223T12Z", "cloud_total", 4): {"value": 20.0, "spatial_footprint": WHITBOURNE},
                ("20261223T12Z", "temperature", 1): {"value": 10.0, "units": "degC"},
            },
            received_utc="2026-12-23T15:05:00Z",
        )
        bad = refresh_hrdps_for_window(
            self.policy,
            [manifest],
            spatial_footprint=ST_JOHNS,
            window_start_utc="2026-12-23T13:00:00Z",
            window_end_utc="2026-12-23T16:00:00Z",
            layers=["cloud_total", "temperature"],
            fetch_layer=bad_fetch,
            now_utc="2026-12-23T16:00:00Z",
            evidence_kind="simulation",
        )
        self.assertEqual(
            [s["reason"] for s in bad["layers"]["cloud_total"]],
            ["out_of_range_percentage", "quality_quarantined", "malformed_payload", "footprint_mismatch"],
        )
        self.assertEqual(bad["layers"]["temperature"][0]["reason"], "unsupported_units")
        self.assertEqual(bad["summary"]["available_slots"], 0)

        # Raw coordinate pair footprint rejected pre-network
        with self.assertRaises(PolicyError):
            refresh_hrdps_for_window(
                self.policy,
                [manifest],
                spatial_footprint="47.56,-52.71",
                window_start_utc="2026-12-23T13:00:00Z",
                window_end_utc="2026-12-23T13:00:00Z",
                layers=["cloud_total"],
                fetch_layer=bad_fetch,
                now_utc="2026-12-23T16:00:00Z",
            )

        # Revoked provider blocked pre-network
        self.policy.revoke_provider(HRDPS_PROVIDER_ID, "test revocation", now_utc="2026-12-23T16:00:00Z")
        rev_calls: list[int] = []
        with self.assertRaises(TransferRejectedError) as ctx:
            refresh_hrdps_for_window(
                self.policy,
                [manifest],
                spatial_footprint=ST_JOHNS,
                window_start_utc="2026-12-23T13:00:00Z",
                window_end_utc="2026-12-23T13:00:00Z",
                layers=["cloud_total"],
                fetch_layer=lambda s, m, l: (rev_calls.append(l), b"")[1],
                now_utc="2026-12-23T16:00:00Z",
            )
        self.assertEqual(ctx.exception.code, "rights_revoked")
        self.assertEqual(rev_calls, [])

    def test_contract_summary_and_readonly_http_route(self) -> None:
        summary = hrdps_contract_summary()
        self.assertEqual(summary["schema_version"], HRDPS_SCHEMA_VERSION)
        self.assertEqual(summary["pricing_model"], "free_public")
        self.assertEqual(summary["member_id"], "deterministic")
        self.assertEqual(summary["max_published_lead_hours"], 48)
        self.assertEqual(summary["cycles_utc"], [0, 6, 12, 18])
        self.assertFalse(summary["silent_fallback_permitted"])
        self.assertEqual(summary["probability_claim_status"], "uncalibrated-withheld")
        self.assertNotIn("db_path", summary)

        client = TestClient(create_app())
        ok = client.get("/avalon/hrdps/layers")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()["schema_version"], HRDPS_SCHEMA_VERSION)
        self.assertEqual(ok.headers.get("cache-control"), "no-store")
        # Reject unexpected query parameters
        self.assertEqual(client.get("/avalon/hrdps/layers?foo=bar").status_code, 400)
        # Reject cross-origin requests
        self.assertEqual(
            client.get("/avalon/hrdps/layers", headers={"origin": "https://evil.example"}).status_code,
            403,
        )


if __name__ == "__main__":
    unittest.main()
