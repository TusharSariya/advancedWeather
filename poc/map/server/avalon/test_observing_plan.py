"""Regression tests for the versioned Avalon observing plan v1 contract."""

from copy import deepcopy
import json
from pathlib import Path
from unittest import TestCase

from fastapi.testclient import TestClient

from poc.map.server.app import create_app
from .event_geometry import JANUARY
from .observing_plan import (
    DISPLAY_TIMEZONE,
    EVENT_CLASSES,
    EVIDENCE_KINDS,
    OBSERVING_METHODS,
    ObservingPlanStore,
    PLAN_KINDS,
    PLAN_SCHEMA_VERSION,
    PlanValidationError,
    TIMING_MODES,
    build_observing_plan,
    check_decision_binding,
    compute_plan_revision,
    evaluate_receipts,
    from_v4_settings,
    parse_local_wall_time,
    parse_rfc3339_instant,
    to_st_johns_display,
    to_v4_settings,
    validate_observing_plan,
)
from .v4_replay import default_settings


SCHEMA_PATH = Path(__file__).with_name("observing_plan.schema.json")


def _base_plan(**overrides):
    plan = {
        "schema_version": PLAN_SCHEMA_VERSION,
        "plan_id": "avalon-test-plan-01",
        "plan_kind": "tonight",
        "replay_ref": None,
        "event": {
            "event_id": "jupiter-opposition-watch",
            "event_class": "planet",
            "target_id": "jupiter",
            "evidence_kind": "retained",
            "provider": {
                "source_id": "weathernext-3",
                "edition": "wn3-rev-synthetic-01",
                "release_utc": "2026-12-23T02:00:00Z",
                "receipt_utc": "2026-12-23T03:36:28.113539Z",
                "expires_utc": "2026-12-30T03:22:10Z",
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
            "candidate_site_ids": ["st-johns", "whitbourne"],
            "map_pin_ref": {"kind": "public-site", "ref_id": "whitbourne"},
            "display_timezone": DISPLAY_TIMEZONE,
        },
        "observing_mode": {
            "method": "visual",
            "timing_mode": "continuous",
            "minimum_continuous_seconds": 600,
            "scheduled_exposure_seconds": None,
            "band": "visible",
            "path_models": ["stationary", "advected", "advected-wide", "strips"],
        },
        "interval": {
            "start_utc": "2026-12-23T21:00:00Z",
            "end_utc": "2026-12-23T23:00:00Z",
            "display_timezone": DISPLAY_TIMEZONE,
        },
        "decision_cutoff": {
            "cutoff_utc": "2026-12-23T21:00:00Z",
        },
        "constraints": {
            "setup_minutes": 15,
            "pack_up_minutes": 10,
            "cooldown_minutes": 0,
            "max_outbound_drive_seconds": 3600,
            "preferred_round_trip_drive_hours": 1,
            "return_deadline_utc": "2026-12-24T04:30:00Z",
            "darkness_preference": "astronomical",
            "min_horizon_clearance_deg": 15,
            "switch_hurdle": 0.15,
            "prices": {"drive": 0.08, "excess": 0, "wait": 0, "regret": 0},
            "legacy_sensitivity": {"strictness": 1, "goal_minutes": 20, "delay_weight": 0},
        },
    }
    plan.update(overrides)
    return plan


class ObservingPlanTests(TestCase):
    def test_schema_file_matches_python_constants(self):
        schema = json.loads(SCHEMA_PATH.read_text())
        self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertEqual(schema["additionalProperties"], False)
        self.assertEqual(schema["properties"]["schema_version"]["const"], PLAN_SCHEMA_VERSION)
        self.assertEqual(tuple(schema["properties"]["plan_kind"]["enum"]), PLAN_KINDS)
        self.assertEqual(
            tuple(schema["properties"]["event"]["properties"]["event_class"]["enum"]),
            EVENT_CLASSES,
        )
        self.assertEqual(
            tuple(schema["properties"]["event"]["properties"]["evidence_kind"]["enum"]),
            EVIDENCE_KINDS,
        )
        self.assertEqual(
            tuple(schema["properties"]["observing_mode"]["properties"]["method"]["enum"]),
            OBSERVING_METHODS,
        )
        self.assertEqual(
            tuple(schema["properties"]["observing_mode"]["properties"]["timing_mode"]["enum"]),
            TIMING_MODES,
        )
        self.assertEqual(
            schema["properties"]["evidence_state"]["properties"]["silent_fallback_permitted"]["const"],
            False,
        )

    def test_round_trip_newfoundland_midnight_crossing(self):
        raw = _base_plan(
            plan_id="nl-midnight-crossing-01",
            interval={
                "start_utc": "2026-12-23T23:30:00-03:30",
                "end_utc": "2026-12-24T01:30:00-03:30",
                "display_timezone": DISPLAY_TIMEZONE,
            },
            decision_cutoff={"cutoff_utc": "2026-12-23T21:00:00Z"},
            constraints={
                **_base_plan()["constraints"],
                "return_deadline_utc": "2026-12-24T06:30:00Z",
            },
        )
        plan = build_observing_plan(raw, now_utc="2026-12-23T21:00:00Z")
        interval = plan["interval"]
        self.assertEqual(interval["start_utc"], "2026-12-24T03:00:00Z")
        self.assertEqual(interval["end_utc"], "2026-12-24T05:00:00Z")
        self.assertEqual(interval["start_local"]["local_date"], "2026-12-23")
        self.assertEqual(interval["end_local"]["local_date"], "2026-12-24")
        self.assertEqual(interval["start_local"]["zone"], "NST")
        self.assertEqual(interval["start_local"]["offset"], "-03:30")
        self.assertTrue(interval["crosses_local_midnight"])
        self.assertEqual(interval["duration_seconds"], 7200)
        # Re-validating serialized plan preserves identical UTC and local bounds.
        verified = validate_observing_plan(json.loads(json.dumps(plan)))
        self.assertEqual(verified["revision"], plan["revision"])
        self.assertEqual(
            parse_rfc3339_instant(interval["start_local"]["iso"]),
            parse_rfc3339_instant("2026-12-24T03:00:00Z"),
        )
        self.assertEqual(
            parse_rfc3339_instant(interval["end_local"]["iso"]),
            parse_rfc3339_instant("2026-12-24T05:00:00Z"),
        )

    def test_dst_fallback_disambiguated_with_explicit_offset(self):
        # 2026-11-01 01:30 occurs twice in America/St_Johns: NDT (-02:30) and NST (-03:30).
        first = parse_local_wall_time("2026-11-01T01:30:00-02:30")
        second = parse_local_wall_time("2026-11-01T01:30:00-03:30")
        self.assertEqual((second - first).total_seconds(), 3600)
        d0 = to_st_johns_display("2026-11-01T04:00:00Z")
        d1 = to_st_johns_display("2026-11-01T05:00:00Z")
        self.assertEqual((d0["zone"], d0["offset"], d0["fold"]), ("NDT", "-02:30", 0))
        self.assertEqual((d1["zone"], d1["offset"], d1["fold"]), ("NST", "-03:30", 1))

    def test_rejects_ambiguous_and_nonexistent_dst_wall_times(self):
        with self.assertRaises(PlanValidationError) as ctx_amb:
            parse_local_wall_time("2026-11-01T01:30:00")
        self.assertEqual(ctx_amb.exception.code, "ambiguous_dst_instant")

        with self.assertRaises(PlanValidationError) as ctx_gap:
            parse_local_wall_time("2026-03-08T02:30:00")
        self.assertEqual(ctx_gap.exception.code, "nonexistent_dst_instant")

        with self.assertRaises(PlanValidationError) as ctx_mismatch:
            parse_local_wall_time("2026-11-01T01:30:00-03:00")
        self.assertEqual(ctx_mismatch.exception.code, "dst_offset_mismatch")

        # Ambiguous wall time directly inside plan interval must also be rejected.
        bad = _base_plan()
        bad["interval"]["start_utc"] = "2026-11-01T01:30:00"
        bad["interval"]["end_utc"] = "2026-11-01T03:00:00Z"
        bad["decision_cutoff"]["cutoff_utc"] = "2026-11-01T00:00:00Z"
        with self.assertRaises(PlanValidationError) as ctx_plan:
            build_observing_plan(bad)
        self.assertEqual(ctx_plan.exception.code, "ambiguous_dst_instant")

        # Cutoff without explicit offset must be rejected.
        no_offset = _base_plan()
        no_offset["decision_cutoff"]["cutoff_utc"] = "2026-12-23T21:00:00"
        with self.assertRaises(PlanValidationError) as ctx_off:
            build_observing_plan(no_offset)
        self.assertEqual(ctx_off.exception.code, "missing_or_invalid_offset")

    def test_pinned_replay_requires_explicit_selection(self):
        raw = _base_plan(
            plan_id="m5-739-replay",
            plan_kind="pinned-replay",
            replay_ref={
                "issue": 739,
                "pin_id": "wn3-360-lead-pin",
                "source_receipt_utc": "2026-12-23T03:36:28.113539Z",
                "expires_utc": "2026-12-30T03:22:10Z",
                "explicit_selection": True,
            },
        )
        plan = build_observing_plan(raw, now_utc="2026-12-23T21:00:00Z")
        self.assertEqual(plan["evidence_state"]["status"], "ready")
        self.assertFalse(plan["evidence_state"]["silent_fallback_permitted"])
        self.assertEqual(plan["evidence_state"]["probability_claim_status"], "uncalibrated-withheld")

        # Missing replay_ref or explicit_selection=False must fail.
        missing_ref = deepcopy(raw)
        missing_ref["replay_ref"] = None
        with self.assertRaises(PlanValidationError) as ctx:
            build_observing_plan(missing_ref)
        self.assertEqual(ctx.exception.code, "missing_replay_ref")

        implicit = deepcopy(raw)
        implicit["replay_ref"]["explicit_selection"] = False
        with self.assertRaises(PlanValidationError) as ctx2:
            build_observing_plan(implicit)
        self.assertEqual(ctx2.exception.code, "implicit_replay_forbidden")

        # Non-replay plan cannot silently carry replay_ref.
        leak = _base_plan(replay_ref=raw["replay_ref"])
        with self.assertRaises(PlanValidationError) as ctx3:
            build_observing_plan(leak)
        self.assertEqual(ctx3.exception.code, "unexpected_replay_ref")

    def test_eligible_upcoming_jupiter_event_date(self):
        # Matches bundled Horizons reference window in event_geometry.JANUARY (computed reference, no expiry).
        raw = _base_plan(
            plan_id="upcoming-jupiter-2027-01-10",
            plan_kind="upcoming",
            event={
                "event_id": "jupiter-jan-2027",
                "event_class": "planet",
                "target_id": "jupiter",
                "evidence_kind": "simulation",
                "provider": {
                    "source_id": "jpl-horizons-reference",
                    "edition": "eop.261218.p270316",
                    "release_utc": "2026-12-18T00:00:00Z",
                    "receipt_utc": "2026-12-22T00:00:00Z",
                    "expires_utc": None,
                    "content_sha256": None,
                },
            },
            interval={
                "start_utc": "2027-01-10T01:30:00Z",
                "end_utc": "2027-01-10T02:00:00Z",
                "display_timezone": DISPLAY_TIMEZONE,
            },
            decision_cutoff={"cutoff_utc": "2027-01-10T00:00:00Z"},
            constraints={
                **_base_plan()["constraints"],
                "return_deadline_utc": "2027-01-10T04:30:00Z",
            },
        )
        self.assertEqual(JANUARY.start, "2027-01-10T00:00:00Z")
        plan = build_observing_plan(raw, now_utc="2027-01-10T00:00:00Z")
        # Because expires_utc is None, freshness is explicitly stale (never silently marked ready).
        self.assertEqual(plan["decision_cutoff"]["freshness_status"], "stale")
        self.assertIn("missing_expires", plan["decision_cutoff"]["stale_reasons"])
        self.assertEqual(plan["evidence_state"]["status"], "stale")
        self.assertEqual(plan["interval"]["start_local"]["iso"], "2027-01-09T22:00:00-03:30")
        self.assertEqual(plan["interval"]["end_local"]["iso"], "2027-01-09T22:30:00-03:30")
        self.assertFalse(plan["interval"]["crosses_local_midnight"])

    def test_late_receipts_excluded_and_missing_stale_expired_marked_unavailable(self):
        cutoff = "2026-12-23T21:00:00Z"
        receipts = [
            {
                "source_id": "weathernext-3",
                "edition": "ok-rev",
                "release_utc": "2026-12-23T02:00:00Z",
                "receipt_utc": "2026-12-23T03:36:28.113539Z",
                "valid_utc": "2026-12-23T22:00:00Z",
                "expires_utc": "2026-12-30T03:22:10Z",
            },
            {
                "source_id": "weathernext-3",
                "edition": "late-rev",
                "release_utc": "2026-12-23T20:00:00Z",
                "receipt_utc": "2026-12-23T21:05:00Z",
                "valid_utc": "2026-12-23T22:00:00Z",
                "expires_utc": "2026-12-30T03:22:10Z",
            },
            {
                "source_id": "hrdps",
                "edition": None,
                "release_utc": "2026-12-23T18:00:00Z",
                "receipt_utc": "2026-12-23T19:00:00Z",
                "valid_utc": "2026-12-23T22:00:00Z",
                "expires_utc": "2026-12-24T06:00:00Z",
            },
        ]
        audit = evaluate_receipts(receipts, cutoff, as_of_utc=cutoff)
        self.assertEqual([r["edition"] for r in audit["accepted"]], ["ok-rev"])
        self.assertEqual(
            {r["reason"] for r in audit["excluded"]},
            {"receipt_after_cutoff", "missing_provider_edition"},
        )

        # Missing/unknown provider must yield unavailable with no silent fallback.
        missing = _base_plan()
        missing["event"]["evidence_kind"] = "unknown"
        missing["event"]["provider"]["receipt_utc"] = None
        missing["event"]["provider"]["edition"] = None
        p_missing = build_observing_plan(missing, now_utc=cutoff)
        self.assertEqual(p_missing["evidence_state"]["status"], "unavailable")
        self.assertIn("provider_unavailable", p_missing["evidence_state"]["unavailable_reasons"])
        self.assertIn("missing_receipt", p_missing["decision_cutoff"]["stale_reasons"])
        self.assertIsNone(p_missing["replay_ref"])
        for view in ("map", "compare", "trip"):
            self.assertEqual(p_missing["evidence_state"]["views"][view]["status"], "unavailable")

        # Receipt arriving after cutoff marks plan unavailable.
        late = _base_plan()
        late["event"]["provider"]["receipt_utc"] = "2026-12-23T21:10:00Z"
        p_late = build_observing_plan(late, now_utc=cutoff)
        self.assertEqual(p_late["evidence_state"]["status"], "unavailable")
        self.assertIn("receipt_after_cutoff", p_late["evidence_state"]["unavailable_reasons"])

        # Expired snapshot marks plan expired.
        p_expired = build_observing_plan(_base_plan(), now_utc="2026-12-31T00:00:00Z")
        self.assertEqual(p_expired["decision_cutoff"]["freshness_status"], "expired")
        self.assertEqual(p_expired["evidence_state"]["status"], "expired")
        self.assertIn("snapshot_expired", p_expired["evidence_state"]["unavailable_reasons"])

        # Late-only receipts force unavailable / no_eligible_receipts.
        p_no_elig = build_observing_plan(_base_plan(), receipts=receipts[1:2], now_utc=cutoff)
        self.assertEqual(p_no_elig["evidence_state"]["status"], "unavailable")
        self.assertIn("no_eligible_receipts", p_no_elig["evidence_state"]["unavailable_reasons"])

    def test_revision_invalidation_across_map_compare_and_trip(self):
        store = ObservingPlanStore()
        notifications = []
        unsubscribe = store.subscribe(lambda p, changed: notifications.append((p["revision"], changed)))
        initial = store.update(_base_plan(), now_utc="2026-12-23T21:00:00Z")
        rev1 = initial["revision"]

        for view in ("map", "compare", "trip"):
            store.bind_decision(view, revision=rev1, decision_id=f"{view}-d1", payload={"ok": True})
            self.assertEqual(store.get_view_decision(view)["decision_id"], f"{view}-d1")

        # Changing target invalidates all three views.
        target_changed = _base_plan()
        target_changed["event"]["target_id"] = "saturn"
        p2 = store.update(target_changed, now_utc="2026-12-23T21:00:00Z")
        self.assertNotEqual(p2["revision"], rev1)
        for view in ("map", "compare", "trip"):
            self.assertIsNone(store.get_view_decision(view))
            vs = p2["evidence_state"]["views"][view]
            self.assertEqual(vs["status"], "invalidated")
            self.assertEqual(vs["bound_revision"], rev1)
            self.assertEqual(vs["changed_fields"], ["event"])
            check = check_decision_binding(p2, view=view, decision_revision=rev1, decision_id=f"{view}-d1")
            self.assertFalse(check["valid"])
            self.assertEqual(check["reason"], "stale_revision")
            with self.assertRaises(PlanValidationError) as ctx:
                store.bind_decision(view, revision=rev1, decision_id=f"{view}-stale")
            self.assertEqual(ctx.exception.code, "stale_revision")

        # Changing time invalidates again.
        time_changed = deepcopy(target_changed)
        time_changed["interval"]["start_utc"] = "2026-12-23T21:30:00Z"
        p3 = store.update(time_changed, now_utc="2026-12-23T21:00:00Z")
        self.assertNotEqual(p3["revision"], p2["revision"])
        self.assertEqual(p3["evidence_state"]["views"]["trip"]["changed_fields"], ["interval"])
        self.assertEqual(notifications[-1][1], ["interval"])
        unsubscribe()

    def test_v4_settings_round_trip_bridge(self):
        settings = default_settings()
        base = _base_plan()
        plan = from_v4_settings(
            settings,
            plan_id="bridge-test-01",
            plan_kind="tonight",
            event=base["event"],
            observer=base["observer"],
            interval=base["interval"],
            decision_cutoff_utc=base["decision_cutoff"]["cutoff_utc"],
            return_deadline_utc=base["constraints"]["return_deadline_utc"],
            now_utc="2026-12-23T21:00:00Z",
        )
        self.assertEqual(to_v4_settings(plan), settings)
        self.assertEqual(plan["revision"], compute_plan_revision(plan))

    def test_rejects_bad_version_private_coords_and_uncalibrated_claims(self):
        cases = []
        bad_ver = _base_plan(schema_version="avalon-observing-plan/v99")
        cases.append((bad_ver, "unsupported_schema_version"))

        bad_coord_top = _base_plan()
        bad_coord_top["latitude"] = 47.56
        cases.append((bad_coord_top, "private_coordinates_forbidden"))

        bad_coord_obs = _base_plan()
        bad_coord_obs["observer"]["origin_ref"]["lon"] = -52.71
        cases.append((bad_coord_obs, "private_coordinates_forbidden"))

        unredacted = _base_plan()
        unredacted["observer"]["origin_ref"]["kind"] = "session-alias"
        unredacted["observer"]["origin_ref"]["private_coordinates_redacted"] = False
        cases.append((unredacted, "private_origin_not_redacted"))

        bad_mode = _base_plan()
        bad_mode["observing_mode"]["method"] = "radar"
        cases.append((bad_mode, "invalid_enum"))

        bad_timing = _base_plan()
        bad_timing["observing_mode"]["timing_mode"] = "scheduled"
        bad_timing["observing_mode"]["scheduled_exposure_seconds"] = None
        cases.append((bad_timing, "invalid_number"))

        bad_fallback = _base_plan()
        bad_fallback["evidence_state"] = {"silent_fallback_permitted": True}
        cases.append((bad_fallback, "silent_fallback_forbidden"))

        bad_prob = _base_plan()
        bad_prob["evidence_state"] = {"probability_claim_status": "calibrated"}
        cases.append((bad_prob, "invalid_enum"))

        for payload, expected_code in cases:
            with self.subTest(expected_code=expected_code):
                with self.assertRaises(PlanValidationError) as ctx:
                    build_observing_plan(payload)
                self.assertEqual(ctx.exception.code, expected_code)

    def test_routes_schema_and_validate_endpoint(self):
        client = TestClient(create_app())
        schema_resp = client.get("/avalon/observing-plan/schema")
        self.assertEqual(schema_resp.status_code, 200)
        self.assertEqual(schema_resp.headers["cache-control"], "no-store")
        self.assertEqual(schema_resp.json()["properties"]["schema_version"]["const"], PLAN_SCHEMA_VERSION)

        mjs_resp = client.get("/observing_plan.mjs")
        self.assertEqual(mjs_resp.status_code, 200)
        self.assertIn("PLAN_SCHEMA_VERSION", mjs_resp.text)

        raw = _base_plan()
        ok = client.post(
            "/avalon/observing-plan/validate",
            json={
                "plan": raw,
                "now_utc": "2026-12-23T21:00:00Z",
                "receipts": [
                    {
                        "source_id": "weathernext-3",
                        "edition": "late",
                        "release_utc": "2026-12-23T20:00:00Z",
                        "receipt_utc": "2026-12-23T22:00:00Z",
                        "valid_utc": "2026-12-23T22:00:00Z",
                        "expires_utc": "2026-12-30T03:22:10Z",
                    }
                ],
            },
        )
        self.assertEqual(ok.status_code, 200, ok.text)
        body = ok.json()
        self.assertEqual(body["status"], "valid")
        self.assertEqual(body["plan"]["evidence_state"]["status"], "unavailable")
        self.assertEqual(body["receipt_audit"]["accepted"], [])
        self.assertEqual(body["receipt_audit"]["excluded"][0]["reason"], "receipt_after_cutoff")

        # Cross-origin, query params, duplicate keys, oversized body, private coordinates rejected.
        self.assertEqual(
            client.post("/avalon/observing-plan/validate", json=raw, headers={"Origin": "https://evil.invalid"}).status_code,
            403,
        )
        self.assertEqual(client.post("/avalon/observing-plan/validate?x=1", json=raw).status_code, 400)
        self.assertEqual(
            client.post(
                "/avalon/observing-plan/validate",
                content='{"plan_id":"a","plan_id":"b"}',
                headers={"Content-Type": "application/json"},
            ).status_code,
            400,
        )
        self.assertEqual(
            client.post(
                "/avalon/observing-plan/validate",
                content="x" * 16385,
                headers={"Content-Type": "application/json"},
            ).status_code,
            413,
        )
        leak = dict(raw, latitude=47.56)
        self.assertEqual(client.post("/avalon/observing-plan/validate", json=leak).status_code, 400)
