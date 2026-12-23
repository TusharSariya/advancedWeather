"""Combined end-to-end integration test for Epic #821 (M6.5 · Run V4 on the actual selected event).

Chains all five live V4 modules and their loopback-guarded HTTP routes:
  POST /avalon/v4/live-request    (v4_live_adapter.py, #837)
  -> POST /avalon/v4/live-scenarios (v4_live_scenarios.py, #842)
  -> POST /avalon/v4/event-success  (v4_event_success.py, #844)
  -> POST /avalon/v4/live-decision  (v4_live_decision.py, #845)
  -> POST /avalon/v4/recompute      (v4_live_recompute.py, #846)

All checks run offline at $0 spend with zero external network calls, zero raw
provider payload commits, and zero private coordinates (ADR 0001 / ADR 0002).
"""

from __future__ import annotations

from contextlib import closing
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from fractions import Fraction
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from fastapi.testclient import TestClient

from poc.map.server.app import create_app
from poc.map.server.avalon.event_index import (
    CoverageSpan,
    EventEdition,
    EventIndex,
    HorizonProfile,
    HorizonSector,
    SkyPoint,
)
from poc.map.server.avalon.observing_plan import DISPLAY_TIMEZONE, PLAN_SCHEMA_VERSION
from poc.map.server.avalon.provider_cache_policy import (
    BudgetCeilings,
    CacheKey,
    FetchResult,
    PricingDeclaration,
    ProviderCachePolicy,
    TransferRequest,
    TransferRights,
)
from poc.map.server.avalon.site_viewing_direction import evaluate_sites_viewing_direction
from poc.map.server.avalon.v4_benchmarks import error_bounds, gap_phase
from poc.map.server.avalon.v4_cloud_inputs import CLOUD_FIELDS
from poc.map.server.avalon.v4_live_adapter import LIVE_REQUEST_SCHEMA_VERSION
from poc.map.server.avalon.v4_live_decision import (
    LIVE_DECISION_SCHEMA_VERSION,
    build_751_opening_request,
)
from poc.map.server.avalon.v4_live_recompute import (
    RECOMPUTE_SCHEMA_VERSION,
    build_751_parked_stop_request,
    freeze_decision,
    verify_decision_chain,
)
from poc.map.server.avalon.v4_live_scenarios import (
    M5_REPLAY_BASELINE_751,
    SCENARIOS_SCHEMA_VERSION,
    build_scenarios_from_retained_wn3,
    compare_with_m5_replay,
)
from poc.map.server.avalon.v4_event_success import EVENT_SUCCESS_SCHEMA_VERSION
from poc.map.server.avalon.v4_replay import default_settings
from poc.map.server.avalon.wn3_refresh import (
    MEMBER_COUNT,
    MEMBER_LABELS,
    MEMBERS,
    WN3_REFRESH_SCHEMA_VERSION,
    CandidateSite,
)


EP_LIVE_REQUEST = "/avalon/v4/live-request"
EP_LIVE_SCENARIOS = "/avalon/v4/live-scenarios"
EP_EVENT_SUCCESS = "/avalon/v4/event-success"
EP_LIVE_DECISION = "/avalon/v4/live-decision"
EP_RECOMPUTE = "/avalon/v4/recompute"
EP_TRIP_V4 = "/avalon/trip-v4"

FORBIDDEN_KEYS = {
    "lat",
    "lon",
    "lng",
    "latitude",
    "longitude",
    "coordinates",
    "coord",
    "coords",
    "gps",
    "trip_success_probability",
    "success_probability",
    "probability_claim",
}
RAW_PAYLOAD_SENTINEL = b"RAW-PRIVATE-PROVIDER-BYTES-DO-NOT-EMIT"

RUN_UTC = "2026-12-23T18:00:00Z"
READINESS_UTC = "2026-12-23T18:30:00Z"
RECEIPT_UTC = "2026-12-23T19:00:00Z"
CUTOFF_UTC = "2026-12-23T21:00:00Z"  # 2026-12-23T17:30:00-03:30 NST
T1_UTC = "2026-12-23T22:00:00Z"      # 18:30 NST
T2_UTC = "2026-12-23T23:00:00Z"      # 19:30 NST
EXPIRES_VALID_UTC = "2026-12-30T00:00:00Z"
EXPIRES_PAST_UTC = "2026-12-23T20:00:00Z"  # Expired before 21:00Z cutoff


def _assert_adr0002_and_privacy(payload: dict, *, context: str) -> None:
    """Recursively ensure no forbidden keys, raw bytes, or uncalibrated claims leak."""
    raw_text = json.dumps(payload, allow_nan=False)
    if RAW_PAYLOAD_SENTINEL.decode("ascii") in raw_text:
        raise AssertionError(f"{context}: raw provider payload sentinel leaked in response")

    def walk(node, path=""):
        if isinstance(node, dict):
            for k, v in node.items():
                if str(k).lower() in FORBIDDEN_KEYS:
                    raise AssertionError(f"{context}: forbidden key '{k}' at {path or '<root>'}")
                walk(v, f"{path}.{k}" if path else str(k))
        elif isinstance(node, list):
            for i, item in enumerate(node):
                walk(item, f"{path}[{i}]")

    walk(payload)
    assert payload.get("silent_fallback_permitted") is False, f"{context}: silent_fallback_permitted must be False"
    assert payload.get("demo_fallback_used") is False, f"{context}: demo_fallback_used must be False"
    assert payload.get("probability_claim_status") == "uncalibrated-withheld", (
        f"{context}: probability_claim_status must be 'uncalibrated-withheld'"
    )


def _post_json(client: TestClient, endpoint: str, body: dict, *, expect_status: int = 200) -> dict:
    resp = client.post(endpoint, json=body)
    assert resp.status_code == expect_status, f"{endpoint} returned {resp.status_code}: {resp.text[:400]}"
    assert "no-store" in resp.headers.get("cache-control", "").lower(), f"{endpoint}: missing Cache-Control: no-store"
    return resp.json()


def _make_plan(
    *,
    plan_id: str = "m65-epic-jupiter-plan",
    event_id: str = "jupiter-m65-2026-12-23",
    evidence_kind: str = "provider",
    cutoff_utc: str = CUTOFF_UTC,
    start_utc: str = T1_UTC,
    end_utc: str = T2_UTC,
    expires_utc: str = EXPIRES_VALID_UTC,
    candidate_sites: list[str] | None = None,
) -> dict:
    return {
        "schema_version": PLAN_SCHEMA_VERSION,
        "plan_id": plan_id,
        "plan_kind": "live",
        "replay_ref": None,
        "event": {
            "event_id": event_id,
            "event_class": "planet",
            "target_id": "jupiter",
            "evidence_kind": evidence_kind,
            "provider": {
                "source_id": "weathernext-3",
                "edition": "wn3-rev-m65",
                "release_utc": RUN_UTC,
                "receipt_utc": RECEIPT_UTC,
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
            "timing_mode": "continuous",
            "minimum_continuous_seconds": 600,
            "scheduled_exposure_seconds": None,
            "band": "visible",
            "path_models": ["stationary", "advected", "advected-wide", "strips"],
        },
        "interval": {
            "start_utc": start_utc,
            "end_utc": end_utc,
            "display_timezone": DISPLAY_TIMEZONE,
        },
        "decision_cutoff": {"cutoff_utc": cutoff_utc},
        "constraints": {
            "setup_minutes": 15,
            "pack_up_minutes": 10,
            "cooldown_minutes": 0,
            "max_outbound_drive_seconds": 3600,
            "preferred_round_trip_drive_hours": 1,
            "return_deadline_utc": "2026-12-24T05:00:00Z",
            "darkness_preference": "astronomical",
            "min_horizon_clearance_deg": 10,
            "switch_hurdle": 0.15,
            "prices": {"drive": 0.08, "excess": 0, "wait": 0, "regret": 0},
            "legacy_sensitivity": {"strictness": 1, "goal_minutes": 20, "delay_weight": 0},
        },
    }


def _build_event_index(*, expires_utc: str = EXPIRES_VALID_UTC, event_id: str = "jupiter-m65-2026-12-23") -> EventIndex:
    idx = EventIndex()
    for site_id in ("st-johns", "whitbourne"):
        idx.register_horizon(
            HorizonProfile(
                site_id=site_id,
                sectors=(HorizonSector(0.0, 360.0, 5.0, 6.0, source="synthetic-horizon"),),
                source="synthetic-horizon",
                edition="h-m65",
            )
        )
    idx.add_coverage(
        CoverageSpan(
            provider_id="test-ephemeris",
            categories=("planets",),
            start_utc="2026-12-23T00:00:00Z",
            end_utc="2026-12-28T00:00:00Z",
            site_ids=("st-johns", "whitbourne"),
            evidence_kind="provider",
            release_utc=RUN_UTC,
            received_utc=RECEIPT_UTC,
            expires_utc=expires_utc,
        )
    )
    idx.add_edition(
        EventEdition(
            event_id=event_id,
            title="Jupiter M6.5 integration window",
            category="planets",
            provider_id="test-ephemeris",
            provider_edition="eph-m65-r1",
            revision="r1",
            revision_seq=1,
            release_utc=RUN_UTC,
            received_utc=RECEIPT_UTC,
            valid_start_utc=T1_UTC,
            valid_end_utc=T2_UTC,
            expires_utc=expires_utc,
            evidence_kind="provider",
            target_id="jupiter",
            site_ids=("st-johns", "whitbourne"),
            content_sha256="b" * 64,
            sky_tracks={
                "st-johns": (
                    SkyPoint(T1_UTC, 150.0, 30.0),
                    SkyPoint(T2_UTC, 175.0, 40.0),
                ),
                "whitbourne": (
                    SkyPoint(T1_UTC, 151.0, 29.5),
                    SkyPoint(T2_UTC, 176.0, 39.5),
                ),
            },
        )
    )
    return idx


def _build_weather_cache(
    tmpdir: Path,
    *,
    expires_utc: str = EXPIRES_VALID_UTC,
    evidence_kind: str = "provider",
    received_utc: str = RECEIPT_UTC,
) -> tuple[ProviderCachePolicy, list[dict]]:
    cache = ProviderCachePolicy(
        tmpdir / "cache.sqlite",
        ceilings=BudgetCeilings(max_bytes=1024 * 1024, max_requests=16, max_cost_usd=0),
        now_fn=lambda: received_utc,
    )
    selectors = []
    for site_id in ("st-johns", "whitbourne"):
        key = CacheKey(
            provider_id="weathernext-3",
            product_id="cloud_cover",
            spatial_footprint=site_id,
            field="total_cloud_cover",
            member_id="member-00",
            revision="wn3-rev-m65",
            valid_start_utc=T1_UTC,
            valid_end_utc=T2_UTC,
            release_utc=RUN_UTC,
        )
        req = TransferRequest(
            key=key,
            expires_utc=expires_utc,
            estimated_bytes=len(RAW_PAYLOAD_SENTINEL) + 64,
            pricing=PricingDeclaration("free_public", unit_rate_usd=0, estimated_cost_usd=0),
            rights=TransferRights(
                licence="CC-BY-4.0",
                store_allowed=True,
                share_allowed=False,
                attribution="Synthetic test WN3",
            ),
            units="1",
            evidence_kind=evidence_kind,
            metadata={"site_ids": ["st-johns", "whitbourne"]},
        )
        cache.get_or_fetch(
            req,
            lambda: FetchResult(
                payload=RAW_PAYLOAD_SENTINEL,
                received_utc=received_utc,
                release_utc=RUN_UTC,
                expires_utc=expires_utc,
            ),
            now_utc=received_utc,
        )
        selectors.append(
            {
                "provider_id": key.provider_id,
                "product_id": key.product_id,
                "spatial_footprint": key.spatial_footprint,
                "field": key.field,
                "member_id": key.member_id,
                "revision": key.revision,
                "valid_start_utc": key.valid_start_utc,
                "valid_end_utc": key.valid_end_utc,
                "release_utc": key.release_utc,
            }
        )
    return cache, selectors


def _make_wn3_result(
    *,
    fill_fn=None,
    sites: tuple[str, ...] = ("st-johns", "whitbourne"),
    valid_times: tuple[str, ...] = (T1_UTC, T2_UTC),
    evidence_kind: str = "provider",
    expires_utc: str = EXPIRES_VALID_UTC,
    received_utc: str = RECEIPT_UTC,
    cutoff_utc: str = CUTOFF_UTC,
) -> dict:
    trajectories: dict[str, dict[str, dict[str, dict[str, float | None]]]] = {}
    member_gaps: list[dict] = []
    for m in MEMBERS:
        label = MEMBER_LABELS[m]
        s_map: dict[str, dict[str, dict[str, float | None]]] = {}
        for site_id in sites:
            f_map: dict[str, dict[str, float | None]] = {f: {} for f in CLOUD_FIELDS}
            for t in valid_times:
                vals = fill_fn(m, site_id, t) if fill_fn else (0.0, 0.0, 0.0, 0.0)
                for f, v in zip(CLOUD_FIELDS, vals, strict=True):
                    f_map[f][t] = v
                    if v is None:
                        member_gaps.append({
                            "member_id": m,
                            "member_label": label,
                            "site_id": site_id,
                            "field": f,
                            "valid_utc": t,
                            "reason": "dropped_frame",
                        })
            s_map[site_id] = f_map
        trajectories[label] = s_map

    return {
        "schema_version": WN3_REFRESH_SCHEMA_VERSION,
        "status": "available",
        "reason": None,
        "provider_id": "weathernext-3",
        "product_id": "wn3-ens-64",
        "evidence_kind": evidence_kind,
        "probability_claim_status": "uncalibrated-withheld",
        "silent_fallback_permitted": False,
        "ensemble_mean_substituted": False,
        "display_timezone": DISPLAY_TIMEZONE,
        "window": {
            "run_utc": RUN_UTC,
            "valid_start_utc": valid_times[0],
            "valid_end_utc": valid_times[-1],
            "valid_times_utc": list(valid_times),
            "decision_cutoff_utc": cutoff_utc,
        },
        "units": {f: "1" for f in CLOUD_FIELDS},
        "member_identity": {
            "expected_member_count": MEMBER_COUNT,
            "expected_member_ids": list(MEMBERS),
            "expected_member_labels": list(MEMBER_LABELS),
            "member_gaps": member_gaps,
        },
        "trajectories": trajectories,
        "provenance": {
            "source": "weathernext-3",
            "revision": "c" * 64,
            "release_utc": RUN_UTC,
            "readiness_utc": READINESS_UTC,
            "received_utc": received_utc,
            "expires_utc": expires_utc,
        },
    }


def _make_viewing_direction(
    *,
    cutoff_utc: str = CUTOFF_UTC,
    expires_utc: str = EXPIRES_VALID_UTC,
    evidence_kind: str = "provider",
    whitbourne_ridge: bool = False,
) -> dict:
    sites = []
    for site_id in ("st-johns", "whitbourne"):
        sectors = [{"azimuth_min_deg": 0.0, "azimuth_max_deg": 360.0, "elevation_deg": 2.0, "margin_deg": 0.5}]
        if site_id == "whitbourne" and whitbourne_ridge:
            sectors = [
                {"azimuth_min_deg": 0.0, "azimuth_max_deg": 170.0, "elevation_deg": 2.0, "margin_deg": 0.5},
                {"azimuth_min_deg": 170.0, "azimuth_max_deg": 190.0, "elevation_deg": 45.0, "margin_deg": 0.5},
                {"azimuth_min_deg": 190.0, "azimuth_max_deg": 360.0, "elevation_deg": 2.0, "margin_deg": 0.5},
            ]
        sites.append({
            "site_id": site_id,
            "label": site_id,
            "access_status": "verified_open",
            "access_disposition": "eligible",
            "access_reasons": [],
            "track": [
                {"utc": T1_UTC, "azimuth_deg": 180.0, "altitude_deg": 35.0},
                {"utc": T2_UTC, "azimuth_deg": 180.0, "altitude_deg": 35.0},
            ],
            "terrain": {
                "site_id": site_id,
                "source": "dem-m65",
                "edition": "m65-v1",
                "product": "dem-horizon",
                "evidence_kind": evidence_kind,
                "release_utc": RUN_UTC,
                "received_utc": RECEIPT_UTC,
                "expires_utc": expires_utc,
                "vertical_datum": "CGVD2013",
                "sector_width_deg": 360.0,
                "resolution_m": 20.0,
                "complete": True,
                "sectors": sectors,
            },
            "buildings": {
                "site_id": site_id,
                "source": "bld-m65",
                "edition": "m65-v1",
                "evidence_kind": evidence_kind,
                "release_utc": RUN_UTC,
                "received_utc": RECEIPT_UTC,
                "expires_utc": expires_utc,
                "vertical_datum": "CGVD2013",
                "covered": True,
                "obstacles": [],
            },
            "lighting": {
                "site_id": site_id,
                "source": "light-m65",
                "edition": "m65-v1",
                "product": "daily",
                "units": "nW cm^-2 sr^-1",
                "date": "2026-12-23",
                "evidence_kind": evidence_kind,
                "release_utc": RUN_UTC,
                "received_utc": RECEIPT_UTC,
                "expires_utc": expires_utc,
                "sectors": [{
                    "azimuth_min_deg": 0.0,
                    "azimuth_max_deg": 360.0,
                    "radiance": 1.0,
                    "local_glare": "none",
                    "snow_flag": "snow_free",
                    "lunar_flag": "none",
                }],
            },
        })
    return evaluate_sites_viewing_direction({
        "decision_cutoff_utc": cutoff_utc,
        "as_of_utc": cutoff_utc,
        "event_id": "jupiter-m65-2026-12-23",
        "target": "jupiter",
        "event_interval": {"start_utc": T1_UTC, "end_utc": T2_UTC},
        "evidence_kind": evidence_kind,
        "min_clearance_deg": 0.0,
        "sites": sites,
    })


def _synthetic_routing_graph(*, whitbourne_out_s: int = 1800, whitbourne_ret_s: int = 1800) -> dict:
    return {
        "schema_version": "avalon-osrm-graph/v1",
        "graph_id": "synthetic-m65-graph",
        "source_edition": "2026-12-20-synthetic",
        "attribution": "Synthetic test graph (OpenStreetMap contributors ODbL 1.0 placeholder)",
        "licence": "ODbL 1.0",
        "pbf_replication_utc": "2026-12-20T00:00:00Z",
        "evidence_mode": "simulation",
        "data_kind": "synthetic_test_graph",
        "edges": [
            {
                "edge_id": "stj-whb",
                "from_site": "st-johns",
                "to_site": "whitbourne",
                "duration_seconds": whitbourne_out_s,
                "distance_meters": 82000,
                "evidence_mode": "simulation",
            },
            {
                "edge_id": "whb-stj",
                "from_site": "whitbourne",
                "to_site": "st-johns",
                "duration_seconds": whitbourne_ret_s,
                "distance_meters": 82000,
                "evidence_mode": "simulation",
            },
        ],
    }


def _supported_drive_payload(
    *,
    access_status: str = "verified_open",
    switch_hurdle: str = "0.15",
    return_deadline_utc: str = "2027-01-11T03:00:00Z",
    max_outbound_drive_seconds: int = 3600,
    viewing_direction_status: str = "clear",
    dropped_worlds_detected: bool = False,
) -> dict:
    hyp = {
        "member_weights": {"member-00": "1/2", "member-01": "1/2"},
        "worlds": [
            {"member": "member-00", "draw": "d0", "weight": "1/2", "outcomes": {"home": "0", "drive": "1"}},
            {"member": "member-01", "draw": "d1", "weight": "1/2", "outcomes": {"home": "0", "drive": "1"}},
        ],
    }
    path_models = ["stationary", "advected", "advected-wide", "strips"]
    return {
        "decision_cutoff_utc": "2027-01-11T00:00:00Z",
        "as_of_utc": "2027-01-11T00:00:00Z",
        "common_window": {"start_utc": "2027-01-11T01:00:00Z", "end_utc": "2027-01-11T02:00:00Z"},
        "home_policy_id": "home",
        "evidence_kind": "simulation",
        "plan_mode": "simulation",
        "path_models": path_models,
        "prices": {
            "preferred_drive_hours": "1",
            "drive": "0.08",
            "excess": "0.04",
            "wait": "0.05",
            "regret": "0.50",
        },
        "switch_hurdle": switch_hurdle,
        "dropped_worlds_detected": dropped_worlds_detected,
        "options": [
            {
                "policy_id": "home",
                "site_id": "st-johns",
                "kind": "stay",
                "outbound_seconds": 0,
                "return_seconds": 0,
                "setup_seconds": 60,
                "packup_seconds": 60,
                "depart_utc": "2027-01-11T00:55:00Z",
                "return_deadline_utc": return_deadline_utc,
                "access_status": "verified_open",
                "viewing_direction_status": "clear",
                "evidence_kind": "simulation",
            },
            {
                "policy_id": "drive",
                "site_id": "whitbourne",
                "kind": "drive",
                "setup_seconds": 60,
                "packup_seconds": 60,
                "max_outbound_drive_seconds": max_outbound_drive_seconds,
                "depart_utc": "2027-01-11T00:20:00Z",
                "return_deadline_utc": return_deadline_utc,
                "access_status": access_status,
                "viewing_direction_status": viewing_direction_status,
                "evidence_kind": "simulation",
            },
        ],
        "routing_request": {
            "decision_cutoff_utc": "2027-01-11T00:00:00Z",
            "as_of_utc": "2027-01-11T00:00:00Z",
            "origin_site_id": "st-johns",
            "departure_utc": "2027-01-11T00:20:00Z",
            "return_deadline_utc": return_deadline_utc,
            "setup_seconds": 60,
            "packup_seconds": 60,
            "max_outbound_drive_seconds": max_outbound_drive_seconds,
            "graph": _synthetic_routing_graph(),
            "candidates": [
                {
                    "site_id": "whitbourne",
                    "label": "Whitbourne",
                    "kind": "public",
                    "access_status": access_status,
                    "disposition": (
                        "eligible" if access_status == "verified_open"
                        else ("excluded" if access_status == "closed" else "unresolved")
                    ),
                }
            ],
        },
        "hypotheses": {m: deepcopy(hyp) for m in path_models},
    }


def _whb_update(
    snapshot_id: str,
    *,
    issued: str,
    published: str,
    receipt: str,
    expires: str = "2026-12-24T04:00:00Z",
    valid: str = "2026-12-23T23:30:00Z",
) -> dict:
    return {
        "feed": "whb-cloud",
        "snapshotId": snapshot_id,
        "source": "synthetic-cloud",
        "model": "fixture-cloud",
        "field": "cloud",
        "statistic": "deterministic",
        "grid": "synthetic",
        "initialization": RUN_UTC,
        "issued": issued,
        "published": published,
        "receipt": receipt,
        "parentReceipts": [],
        "expires": expires,
        "ready": True,
        "revision": snapshot_id,
        "validTimes": [valid],
        "cachedTimes": [valid],
        "intervals": {valid: [T1_UTC, valid]},
    }


def _serialize_751_opening_payload(**kwargs) -> dict:
    """Convert Fraction fields from build_751_opening_request to JSON-safe strings."""
    raw = build_751_opening_request(**kwargs)

    def convert(obj):
        if isinstance(obj, Fraction):
            return str(obj)
        if isinstance(obj, dict):
            return {k: convert(v) for k, v in obj.items()}
        if isinstance(obj, (list, tuple)):
            return [convert(v) for v in obj]
        return obj

    return convert(raw)


class TestM6Epic5Integration(unittest.TestCase):
    """Combined end-to-end M6.5 integration verification across all five V4 live modules."""

    def test_full_five_route_http_pipeline_and_expired_source_replay(self):
        with tempfile.TemporaryDirectory() as td:
            tmpdir = Path(td)
            cache, selectors = _build_weather_cache(tmpdir, expires_utc=EXPIRES_VALID_UTC)
            try:
                app = create_app()
                app.state.event_index = _build_event_index(expires_utc=EXPIRES_VALID_UTC)
                app.state.provider_cache_policy = cache
                client = TestClient(app)

                # --- Security & contract checks across all 5 HTTP routes ---
                for ep in (EP_LIVE_REQUEST, EP_LIVE_SCENARIOS, EP_EVENT_SUCCESS, EP_LIVE_DECISION, EP_RECOMPUTE):
                    xo = client.post(ep, json={}, headers={"Origin": "https://evil.example"})
                    self.assertEqual(xo.status_code, 403, f"{ep} must reject cross-origin POST")
                    dup = client.post(
                        ep,
                        content='{"a": 1, "a": 2}',
                        headers={"Content-Type": "application/json"},
                    )
                    self.assertEqual(dup.status_code, 400, f"{ep} must reject duplicate JSON keys")

                # --- Step 1: POST /avalon/v4/live-request (#837) ---
                s1 = _post_json(
                    client,
                    EP_LIVE_REQUEST,
                    {
                        "plan": _make_plan(),
                        "weather_selectors": selectors,
                        "now_utc": CUTOFF_UTC,
                    },
                )
                self.assertEqual(s1["schema_version"], LIVE_REQUEST_SCHEMA_VERSION)
                self.assertEqual(s1["mode"], "live_plan")
                self.assertEqual(s1["status"], "ready")
                self.assertTrue(s1["v4_inputs_ready"])
                self.assertFalse(s1["replay_selected"])
                self.assertEqual(s1["display_timezone"], DISPLAY_TIMEZONE)
                _assert_adr0002_and_privacy(s1, context="step1-live-request")

                # --- Step 2: POST /avalon/v4/live-scenarios (#842) ---
                # Native 64-member WN3 cloud trajectories: members 0..35 clear, 36..55 cloudy, 56..63 dropped.
                def _fill_64(member_id: int, site_id: str, valid_utc: str):
                    if member_id < 36:
                        return (0.0, 0.0, 0.0, 0.0)
                    if member_id < 56:
                        return (0.8, 0.5, 0.2, 0.9)
                    return (None, None, None, None)

                wn3 = _make_wn3_result(fill_fn=_fill_64, evidence_kind="provider")
                vd = _make_viewing_direction(evidence_kind="provider", whitbourne_ridge=True)
                s2 = _post_json(
                    client,
                    EP_LIVE_SCENARIOS,
                    {
                        "live_request": s1,
                        "wn3_result": wn3,
                        "viewing_direction": vd,
                        "assume_cell_union": True,
                        "now_utc": CUTOFF_UTC,
                    },
                )
                self.assertEqual(s2["schema_version"], SCENARIOS_SCHEMA_VERSION)
                self.assertFalse(s2["coverage"]["renormalization_applied"])
                self.assertEqual(s2["coverage"]["paired_complete_members"], 56)
                self.assertEqual(s2["coverage"]["paired_missing_members"], 8)
                self.assertEqual(s2["coverage"]["total_mass"]["exact"], "1/1")
                self.assertEqual(s2["display_timezone"], DISPLAY_TIMEZONE)
                _assert_adr0002_and_privacy(s2, context="step2-live-scenarios")

                # Evidence separation: simulation weather MUST be blocked on provider live plan.
                wn3_sim = _make_wn3_result(fill_fn=_fill_64, evidence_kind="simulation")
                s2_leak = _post_json(
                    client,
                    EP_LIVE_SCENARIOS,
                    {"live_request": s1, "wn3_result": wn3_sim, "viewing_direction": None, "now_utc": CUTOFF_UTC},
                )
                self.assertEqual(s2_leak["status"], "unavailable")
                gap_codes = {g["code"] for g in s2_leak["gaps"]}
                self.assertIn("simulation_disallowed_for_non_simulation_plan", gap_codes)
                _assert_adr0002_and_privacy(s2_leak, context="step2-sim-leak-blocked")

                # --- Step 3: POST /avalon/v4/event-success (#844) ---
                # Feed Step 2's actual JSON output directly into Step 3 with unsupported telescope seeing.
                event_vis = {
                    "event_class": "planets",
                    "event_id": "jupiter-m65-2026-12-23",
                    "evidence_kind": "provider",
                    "release_utc": RUN_UTC,
                    "received_utc": RECEIPT_UTC,
                    "expires_utc": EXPIRES_VALID_UTC,
                    "sites": {
                        "st-johns": {"site_id": "st-johns", "status": "available", "intervals": [{"start_utc": T1_UTC, "end_utc": T2_UTC}]},
                        "whitbourne": {"site_id": "whitbourne", "status": "available", "intervals": [{"start_utc": T1_UTC, "end_utc": T2_UTC}]},
                    },
                }
                s3 = _post_json(
                    client,
                    EP_EVENT_SUCCESS,
                    {
                        "scenarios": s2,
                        "event_visibility": event_vis,
                        "session": {
                            "window_start_utc": T1_UTC,
                            "window_end_utc": T2_UTC,
                            "recording_duration_seconds": 600,
                            "exposure_duration_seconds": 600,
                            "visual_duration_seconds": 600,
                            "telescope_duration_seconds": 600,
                            "scheduled_start_utc": T1_UTC,
                        },
                        "optics": {
                            "visual_contrast_ok": True,
                            "seeing_supported": False,
                            "dew_supported": True,
                        },
                        "decision_cutoff_utc": CUTOFF_UTC,
                        "as_of_utc": CUTOFF_UTC,
                        "plan_mode": "live_plan",
                    },
                )
                self.assertEqual(s3["schema_version"], EVENT_SUCCESS_SCHEMA_VERSION)
                for site_id in ("st-johns", "whitbourne"):
                    for mode_name in ("continuous_recording", "scheduled_exposure", "visual", "telescope"):
                        ms = s3["sites"][site_id]["modes"][mode_name]
                        self.assertEqual(ms["mass"]["total"]["exact"], "1/1")
                        self.assertFalse(ms["renormalization_applied"])
                        self.assertTrue(ms["member_identity_preserved"])
                # Unsupported telescope optics produce explicit unknown without collapsing other modes.
                first_clear_world = next(w for w in s3["worlds"] if w["member_label"] == "member-00")
                stj_modes = first_clear_world["sites"]["st-johns"]["modes"]
                self.assertEqual(stj_modes["telescope"]["status"], "unknown")
                self.assertIsNone(stj_modes["telescope"]["quality"])
                self.assertEqual(stj_modes["visual"]["status"], "pass")
                self.assertEqual(stj_modes["continuous_recording"]["status"], "pass")
                _assert_adr0002_and_privacy(s3, context="step3-event-success")

                # --- Step 4: POST /avalon/v4/live-decision (#845) ---
                # Feed Step 3's actual JSON output directly into Step 4 for telescope mode -> justified abstention.
                s4 = _post_json(
                    client,
                    EP_LIVE_DECISION,
                    {
                        "decision_cutoff_utc": CUTOFF_UTC,
                        "as_of_utc": CUTOFF_UTC,
                        "common_window": {"start_utc": T1_UTC, "end_utc": T2_UTC},
                        "event_success": s3,
                        "mode": "telescope",
                        "path_models": ["stationary"],
                        "evidence_kind": "provider",
                        "plan_mode": "live_plan",
                        "options": [
                            {"policy_id": "home", "site_id": "st-johns", "kind": "stay", "access_status": "verified_open", "evidence_kind": "provider"},
                            {"policy_id": "drive", "site_id": "whitbourne", "kind": "drive", "outbound_seconds": 1800, "return_seconds": 1800, "access_status": "verified_open", "evidence_kind": "provider"},
                        ],
                    },
                )
                self.assertEqual(s4["schema_version"], LIVE_DECISION_SCHEMA_VERSION)
                self.assertEqual(s4["action"], "abstain")
                self.assertIsNone(s4["recommended_site_id"])
                self.assertIsNone(s4["winner_site_id"])
                self.assertEqual(s4["pivotal_uncertainty"]["kind"], "missing_mass")
                self.assertEqual(s4["pivotal_uncertainty"]["missing_mass"], 1.0)
                self.assertNotIn("completion_budget_exceeded", s4["reasons"])
                self.assertIn("missing_mass_prevents_winner:1.0000", s4["reasons"])
                s4_pair = next(r for r in s4["paired_margins"] if r["candidate"] == "home" and r["rival"] == "drive")
                self.assertEqual(s4_pair["utility_exact"], ["0/1", "1/1"])
                _assert_adr0002_and_privacy(s4, context="step4-live-decision")

                # Partial-coverage visual mode (20 partial-cloud + 8 dropped = 28 unknowns at st-johns -> 2^28 > MAX_COMPLETIONS)
                # now solves in exact O(N) linear time without hanging or renormalizing unknown/dropped mass.
                # Whitbourne fails outright (45-deg terrain ridge blocks target at azimuth 180 deg, altitude 35 deg),
                # so even when all 28 unknown/dropped worlds fail at st-johns, home retains a strict +9/16 floor.
                s4_visual = _post_json(
                    client,
                    EP_LIVE_DECISION,
                    {
                        "decision_cutoff_utc": CUTOFF_UTC,
                        "as_of_utc": CUTOFF_UTC,
                        "common_window": {"start_utc": T1_UTC, "end_utc": T2_UTC},
                        "event_success": s3,
                        "mode": "visual",
                        "path_models": ["stationary"],
                        "evidence_kind": "provider",
                        "plan_mode": "live_plan",
                        "options": [
                            {"policy_id": "home", "site_id": "st-johns", "kind": "stay", "access_status": "verified_open", "evidence_kind": "provider"},
                            {"policy_id": "drive", "site_id": "whitbourne", "kind": "drive", "outbound_seconds": 1800, "return_seconds": 1800, "access_status": "verified_open", "evidence_kind": "provider"},
                        ],
                    },
                )
                self.assertEqual(s4_visual["status"], "decided")
                self.assertEqual(s4_visual["action"], "stay")
                self.assertEqual(s4_visual["winner_site_id"], "st-johns")
                self.assertNotIn("completion_budget_exceeded", s4_visual["reasons"])
                self.assertEqual(s3["sites"]["whitbourne"]["modes"]["visual"]["mass"]["fail"]["exact"], "1/1")
                self.assertEqual(s3["sites"]["st-johns"]["modes"]["visual"]["mass"]["unknown"]["exact"], "7/16")
                self.assertAlmostEqual(
                    s4_visual["pivotal_uncertainty"]["missing_mass"],
                    s3["sites"]["st-johns"]["modes"]["visual"]["mass"]["unknown"]["value"],
                    places=12,
                )
                s4v_pair = next(r for r in s4_visual["paired_margins"] if r["candidate"] == "home" and r["rival"] == "drive")
                self.assertEqual(s4v_pair["utility_exact"], ["9/16", "1/1"])
                _assert_adr0002_and_privacy(s4_visual, context="step4-live-decision-visual")

                # --- Step 5: POST /avalon/v4/recompute (#846) ---
                # Freeze Step 4's actual output as D0; late update at 21:05Z is excluded at 21:00Z,
                # then admitted at 21:10Z in immutable revision D1.
                d0 = freeze_decision(s4)
                d0_snapshot = deepcopy(d0)
                late_update = _whb_update(
                    "whb-update-2105",
                    issued="2026-12-23T21:02:00Z",
                    published="2026-12-23T21:03:00Z",
                    receipt="2026-12-23T21:05:00Z",
                )
                sig_cfg = {
                    "feed": "whb-cloud",
                    "previous_snapshot": "whb-initial-2000",
                    "signals": {"whb-update-2105": "clearing"},
                    "arrival": T1_UTC,
                    "setup": "2026-12-23T22:30:00Z",
                    "end": "2026-12-23T23:30:00Z",
                    "action_map": {
                        "clearing": "delayed_departure",
                        "stale": "recheck",
                        "absent": "recheck",
                        "uninformative": "recheck",
                    },
                }
                dep_opts = [
                    {"choice": "stay", "policy_id": "home", "site_id": "st-johns", "outbound_seconds": 0, "return_seconds": 0},
                    {"choice": "recheck", "policy_id": "recheck-home", "site_id": "st-johns", "wait_seconds": 600},
                    {"choice": "delayed_departure", "policy_id": "delayed-whb", "site_id": "whitbourne", "outbound_seconds": 1800, "return_seconds": 1800},
                ]
                s5_at_2100 = _post_json(
                    client,
                    EP_RECOMPUTE,
                    {
                        "prior_decision": d0,
                        "stage": "home_departure",
                        "location_status": "home",
                        "decision_cutoff_utc": CUTOFF_UTC,
                        "as_of_utc": CUTOFF_UTC,
                        "common_window": {"start_utc": "2026-12-23T22:30:00Z", "end_utc": "2026-12-23T23:30:00Z"},
                        "received_updates": [late_update],
                        "signal_config": sig_cfg,
                        "departure_options": dep_opts,
                        "evidence_kind": "provider",
                        "plan_mode": "live_plan",
                        "path_models": ["stationary"],
                        "require_all_path_models": False,
                    },
                )
                self.assertEqual(s5_at_2100["schema_version"], RECOMPUTE_SCHEMA_VERSION)
                self.assertEqual(s5_at_2100["exclusions_by_kind"].get("late"), ["whb-update-2105"])
                self.assertEqual(s5_at_2100["action"], "recheck")
                self.assertEqual(d0, d0_snapshot, "D0 must remain byte-for-byte immutable")
                _assert_adr0002_and_privacy(s5_at_2100, context="step5-recompute-2100z")

                s5_d1 = _post_json(
                    client,
                    EP_RECOMPUTE,
                    {
                        "prior_decision": d0,
                        "stage": "home_departure",
                        "location_status": "home",
                        "decision_cutoff_utc": "2026-12-23T21:10:00Z",
                        "as_of_utc": "2026-12-23T21:10:00Z",
                        "common_window": {"start_utc": "2026-12-23T22:30:00Z", "end_utc": "2026-12-23T23:30:00Z"},
                        "received_updates": [late_update],
                        "signal_config": sig_cfg,
                        "departure_options": dep_opts,
                        "evidence_kind": "provider",
                        "plan_mode": "live_plan",
                        "path_models": ["stationary"],
                        "require_all_path_models": False,
                    },
                )
                self.assertEqual(s5_d1["revision_index"], 1)
                self.assertEqual(s5_d1["parent_decision_id"], d0["decision_id"])
                self.assertEqual(s5_d1["prior_decision_sha256"], d0["decision_sha256"])
                self.assertTrue(s5_d1["prior_decision_preserved"])
                self.assertEqual(s5_d1["revision_diff"]["cutoff_changed"]["elapsed_seconds"], 600.0)
                self.assertIn("whb-update-2105", s5_d1["revision_diff"]["received_updates_delta"]["added_snapshot_ids"])
                self.assertEqual(s5_d1["decision_cutoff_local"]["zone"], "NST")
                chain_check = verify_decision_chain([d0, s5_d1])
                self.assertTrue(chain_check["valid"])
                _assert_adr0002_and_privacy(s5_d1, context="step5-recompute-2110z")

                # Tampered prior decision must be rejected.
                tampered_d0 = deepcopy(d0)
                tampered_d0["action"] = "drive"
                bad_chain = _post_json(
                    client,
                    EP_RECOMPUTE,
                    {
                        "prior_decision": tampered_d0,
                        "stage": "home_departure",
                        "location_status": "home",
                        "decision_cutoff_utc": "2026-12-23T21:10:00Z",
                        "common_window": {"start_utc": "2026-12-23T22:30:00Z", "end_utc": "2026-12-23T23:30:00Z"},
                        "received_updates": [],
                        "signal_config": sig_cfg,
                        "evidence_kind": "provider",
                        "plan_mode": "live_plan",
                    },
                    expect_status=400,
                )
                self.assertEqual(bad_chain["code"], "prior_decision_tampered")

                # Unparked/driving recheck must be rejected.
                unparked = _post_json(
                    client,
                    EP_RECOMPUTE,
                    {
                        "prior_decision": d0,
                        "stage": "parked_stop",
                        "location_status": "driving",
                        "decision_cutoff_utc": "2026-12-23T21:10:00Z",
                        "common_window": {"start_utc": "2026-12-23T22:30:00Z", "end_utc": "2026-12-23T23:30:00Z"},
                        "received_updates": [],
                        "signal_config": sig_cfg,
                        "evidence_kind": "provider",
                        "plan_mode": "live_plan",
                    },
                    expect_status=400,
                )
                self.assertEqual(unparked["code"], "unparked_en_route_recheck_forbidden")
            finally:
                pass

        # --- EXPIRED-SOURCE FULL 5-ROUTE REPLAY: NO STALE RECOMMENDATION SURVIVES ---
        with tempfile.TemporaryDirectory() as td_exp:
            cache_exp, sel_exp = _build_weather_cache(
                Path(td_exp),
                expires_utc=EXPIRES_PAST_UTC,
                received_utc="2026-12-23T18:45:00Z",
            )
            try:
                app_exp = create_app()
                app_exp.state.event_index = _build_event_index(expires_utc=EXPIRES_PAST_UTC)
                app_exp.state.provider_cache_policy = cache_exp
                client_exp = TestClient(app_exp)

                e1 = _post_json(
                    client_exp,
                    EP_LIVE_REQUEST,
                    {
                        "plan": _make_plan(expires_utc=EXPIRES_PAST_UTC),
                        "weather_selectors": sel_exp,
                        "now_utc": CUTOFF_UTC,
                    },
                )
                self.assertEqual(e1["status"], "expired")
                self.assertFalse(e1["v4_inputs_ready"])
                self.assertFalse(e1["demo_fallback_used"])
                _assert_adr0002_and_privacy(e1, context="expired-step1")

                wn3_exp = _make_wn3_result(expires_utc=EXPIRES_PAST_UTC, received_utc="2026-12-23T18:45:00Z")
                vd_exp = _make_viewing_direction(expires_utc=EXPIRES_PAST_UTC)
                e2 = _post_json(
                    client_exp,
                    EP_LIVE_SCENARIOS,
                    {"live_request": e1, "wn3_result": wn3_exp, "viewing_direction": vd_exp, "now_utc": CUTOFF_UTC},
                )
                self.assertIn(e2["status"], ("expired", "unavailable"))
                self.assertEqual(e2["coverage"]["frames"]["eligible"], 0)
                self.assertEqual(e2["coverage"]["paired_missing_mass"]["exact"], "1/1")
                _assert_adr0002_and_privacy(e2, context="expired-step2")

                e3 = _post_json(
                    client_exp,
                    EP_EVENT_SUCCESS,
                    {
                        "scenarios": e2,
                        "event_visibility": {
                            "event_class": "planets",
                            "event_id": "jupiter-m65-2026-12-23",
                            "evidence_kind": "provider",
                            "release_utc": RUN_UTC,
                            "received_utc": "2026-12-23T18:45:00Z",
                            "expires_utc": EXPIRES_PAST_UTC,
                            "sites": {
                                "st-johns": {"site_id": "st-johns", "status": "available", "intervals": [{"start_utc": T1_UTC, "end_utc": T2_UTC}]},
                                "whitbourne": {"site_id": "whitbourne", "status": "available", "intervals": [{"start_utc": T1_UTC, "end_utc": T2_UTC}]},
                            },
                        },
                        "session": {
                            "window_start_utc": T1_UTC,
                            "window_end_utc": T2_UTC,
                            "recording_duration_seconds": 600,
                        },
                        "decision_cutoff_utc": CUTOFF_UTC,
                        "as_of_utc": CUTOFF_UTC,
                        "plan_mode": "live_plan",
                    },
                )
                for w in e3["worlds"]:
                    for site_res in w["sites"].values():
                        for mode_res in site_res["modes"].values():
                            self.assertNotEqual(mode_res["status"], "pass", "Expired source must never pass")
                _assert_adr0002_and_privacy(e3, context="expired-step3")

                e4 = _post_json(
                    client_exp,
                    EP_LIVE_DECISION,
                    {
                        "decision_cutoff_utc": CUTOFF_UTC,
                        "as_of_utc": CUTOFF_UTC,
                        "common_window": {"start_utc": T1_UTC, "end_utc": T2_UTC},
                        "event_success": e3,
                        "weather_schedule": {"state": "offline", "expired_providers": ["wn3"], "evidence_kind": "provider"},
                        "mode": "continuous_recording",
                        "path_models": ["stationary"],
                        "evidence_kind": "provider",
                        "plan_mode": "live_plan",
                        "options": [
                            {"policy_id": "home", "site_id": "st-johns", "kind": "stay", "access_status": "verified_open", "evidence_kind": "provider"},
                            {"policy_id": "drive", "site_id": "whitbourne", "kind": "drive", "outbound_seconds": 1800, "return_seconds": 1800, "access_status": "verified_open", "evidence_kind": "provider"},
                        ],
                    },
                )
                self.assertEqual(e4["status"], "expired")
                self.assertEqual(e4["action"], "abstain")
                self.assertIsNone(e4["recommended_site_id"])
                self.assertIsNone(e4["winner_site_id"])
                _assert_adr0002_and_privacy(e4, context="expired-step4")

                # Without weather_schedule gate, expired 64-member event_success still abstains cleanly (no hang).
                e4_no_sched = _post_json(
                    client_exp,
                    EP_LIVE_DECISION,
                    {
                        "decision_cutoff_utc": CUTOFF_UTC,
                        "as_of_utc": CUTOFF_UTC,
                        "common_window": {"start_utc": T1_UTC, "end_utc": T2_UTC},
                        "event_success": e3,
                        "mode": "continuous_recording",
                        "path_models": ["stationary"],
                        "evidence_kind": "provider",
                        "plan_mode": "live_plan",
                        "options": [
                            {"policy_id": "home", "site_id": "st-johns", "kind": "stay", "access_status": "verified_open", "evidence_kind": "provider"},
                            {"policy_id": "drive", "site_id": "whitbourne", "kind": "drive", "outbound_seconds": 1800, "return_seconds": 1800, "access_status": "verified_open", "evidence_kind": "provider"},
                        ],
                    },
                )
                self.assertEqual(e4_no_sched["status"], "unavailable")
                self.assertEqual(e4_no_sched["action"], "abstain")
                self.assertIsNone(e4_no_sched["recommended_site_id"])
                self.assertIsNone(e4_no_sched["winner_site_id"])
                self.assertIn("event_visibility_expired", e4_no_sched["reasons"])
                _assert_adr0002_and_privacy(e4_no_sched, context="expired-step4-no-schedule")

                e5_req = build_751_parked_stop_request(qualifier="expired")
                e5 = _post_json(client_exp, EP_RECOMPUTE, e5_req)
                self.assertEqual(e5["action"], "return")
                self.assertTrue(e5["exclusions_by_kind"].get("expired"))
                _assert_adr0002_and_privacy(e5, context="expired-step5")

                print(json.dumps({
                    "m6_epic5_pipeline": "PASS",
                    "step1_status": s1["status"],
                    "step2_paired_complete": s2["coverage"]["paired_complete_members"],
                    "step2_paired_missing": s2["coverage"]["paired_missing_members"],
                    "step3_telescope_status": stj_modes["telescope"]["status"],
                    "step4_action": s4["action"],
                    "step5_d1_elapsed_s": s5_d1["revision_diff"]["cutoff_changed"]["elapsed_seconds"],
                    "expired_step1_status": e1["status"],
                    "expired_step2_eligible": e2["coverage"]["frames"]["eligible"],
                    "expired_step4_status": e4["status"],
                    "expired_step4_action": e4["action"],
                    "expired_step5_action": e5["action"],
                }, sort_keys=True))
            finally:
                pass

    def test_751_opening_reversal_parked_stop_and_m5_trip_v4_parity(self):
        app = create_app()
        client = TestClient(app)
        oracle = gap_phase()["final"]

        # Compare directly against live pinned M5 /avalon/trip-v4 response.
        trip_resp = client.post(EP_TRIP_V4, json=default_settings())
        self.assertEqual(trip_resp.status_code, 200)
        trip_v4 = trip_resp.json()

        # Unknown timing weights [0, 1] -> tie & abstain.
        u_res = _post_json(client, EP_LIVE_DECISION, _serialize_751_opening_payload(late_lower=0, late_upper=1))
        self.assertEqual(u_res["action"], "abstain")
        u_pair = next(r for r in u_res["paired_margins"] if r["candidate"] == "drive" and r["rival"] == "home")
        self.assertEqual(u_pair["utility"], [float(v) for v in oracle["full_margin"]])
        self.assertEqual(u_pair["utility_exact"], ["-27/25", "23/25"])
        self.assertAlmostEqual(u_pair["tie_weight"], 0.54, places=12)
        self.assertEqual(u_res["pivotal_uncertainty"]["kind"], "timing_weights")

        m5_unk = next(
            r for r in trip_v4["opening"]["unknown"]["comparisons"]
            if (r["candidate"], r["rival"]) == ("drive", "home")
        )
        self.assertEqual(u_pair["utility"], m5_unk["utility"])

        # Stipulated late weights [0.60, 0.80] -> fails switch hurdle & abstains.
        b_res = _post_json(
            client,
            EP_LIVE_DECISION,
            _serialize_751_opening_payload(late_lower=Fraction(3, 5), late_upper=Fraction(4, 5)),
        )
        self.assertEqual(b_res["action"], "abstain")
        b_pair = next(r for r in b_res["paired_margins"] if r["candidate"] == "drive" and r["rival"] == "home")
        self.assertEqual(b_pair["utility"], [float(v) for v in oracle["conditional_margin"]])
        self.assertEqual(b_res["pivotal_uncertainty"]["kind"], "switch_hurdle")

        # Hoeffding simultaneous sampling control -> matches M5 allowance within rounding pad.
        s_res = _post_json(
            client,
            EP_LIVE_DECISION,
            _serialize_751_opening_payload(
                late_lower=Fraction(3, 5),
                late_upper=Fraction(4, 5),
                switch_hurdle=Fraction(15, 100),
                with_sampling_control=True,
            ),
        )
        self.assertEqual(s_res["action"], "abstain")
        self.assertEqual(s_res["pivotal_uncertainty"]["kind"], "sampling_error")
        m5_allowance = trip_v4["opening"]["samplingControl"]["samplingAllowance"]
        self.assertAlmostEqual(s_res["sampling_allowance"], m5_allowance, places=12)
        self.assertAlmostEqual(s_res["sampling_allowance"], error_bounds()["allowance"], places=12)

        # Parked-stop parity across all 5 qualifiers.
        expected_actions = {
            "informative": ("continue", "1/1"),
            "late": ("return", "2/5"),
            "absent": ("return", "2/5"),
            "uninformative": ("return", "2/5"),
            "expired": ("return", "2/5"),
        }
        for qualifier, (exp_action, exp_drive_exact) in expected_actions.items():
            res = _post_json(client, EP_RECOMPUTE, build_751_parked_stop_request(qualifier=qualifier))
            self.assertEqual(res["action"], exp_action, f"qualifier={qualifier}")
            self.assertEqual(res["drive_hours_exact"], exp_drive_exact, f"qualifier={qualifier}")
            _assert_adr0002_and_privacy(res, context=f"751-parked-{qualifier}")

    def test_hurdle_gated_synthetic_drive_and_revocations(self):
        client = TestClient(create_app())

        # Baseline supported synthetic drive clears hurdle and wins.
        win = _post_json(client, EP_LIVE_DECISION, _supported_drive_payload())
        self.assertEqual(win["action"], "drive")
        self.assertEqual(win["winner_site_id"], "whitbourne")
        self.assertTrue(win["has_simulation"])
        pair = next(r for r in win["paired_margins"] if r["candidate"] == "drive" and r["rival"] == "home")
        self.assertEqual(pair["utility_exact"], ["23/25", "23/25"])
        _assert_adr0002_and_privacy(win, context="synthetic-drive-win")

        # Every tightening immediately revokes the drive win.
        revocations = [
            ("deadline", {"return_deadline_utc": "2027-01-11T02:20:00Z"}, "excluded"),
            ("drive_cap", {"max_outbound_drive_seconds": 1200}, "excluded"),
            ("access_closed", {"access_status": "closed"}, "excluded"),
            ("access_unknown", {"access_status": "unknown"}, "unresolved"),
            ("switch_hurdle", {"switch_hurdle": "0.95"}, "abstain"),
            ("obstructed_dir", {"viewing_direction_status": "obstructed"}, "excluded"),
            ("dropped_worlds", {"dropped_worlds_detected": True}, "abstain"),
        ]
        for label, overrides, kind in revocations:
            res = _post_json(client, EP_LIVE_DECISION, _supported_drive_payload(**overrides))
            self.assertNotEqual(res["action"], "drive", f"{label} must revoke drive win")
            self.assertNotEqual(res["winner_site_id"], "whitbourne", f"{label} must clear winner_site_id")
            if kind == "unresolved":
                self.assertEqual(res["action"], "abstain")
                self.assertIsNone(res["winner_site_id"])
                self.assertTrue(any(x["site_id"] == "whitbourne" for x in res["unresolved_alternatives"]))
            elif kind == "excluded":
                self.assertTrue(any(x["site_id"] == "whitbourne" for x in res["excluded_alternatives"]))
            else:
                self.assertEqual(res["action"], "abstain")
            _assert_adr0002_and_privacy(res, context=f"revocation-{label}")

    def test_short_opening_recording_vs_fixed_exposure_and_dropped_frame_anti_inflation(self):
        client = TestClient(create_app())

        # Case A: 90s opening aligned at 01:05Z -> 60s recording PASS, 180s fixed exposure FAIL.
        a = _post_json(
            client,
            EP_EVENT_SUCCESS,
            {
                "openings": [{
                    "world_id": "short-aligned",
                    "member_id": 0,
                    "member_label": "member-00",
                    "weight": "1",
                    "sites": {
                        "st-johns": {
                            "access_status": "open",
                            "clear_intervals": [{"start_utc": "2026-12-23T01:05:00Z", "end_utc": "2026-12-23T01:06:30Z"}],
                        }
                    },
                }],
                "event_visibility": {
                    "event_class": "deep_sky",
                    "event_id": "m31-short",
                    "evidence_kind": "simulation",
                    "release_utc": "2026-12-22T18:00:00Z",
                    "received_utc": "2026-12-23T00:10:00Z",
                    "expires_utc": EXPIRES_VALID_UTC,
                    "sites": {
                        "st-johns": {"status": "available", "intervals": [{"start_utc": "2026-12-23T01:00:00Z", "end_utc": "2026-12-23T01:30:00Z"}]},
                    },
                },
                "session": {
                    "window_start_utc": "2026-12-23T01:00:00Z",
                    "window_end_utc": "2026-12-23T01:30:00Z",
                    "recording_duration_seconds": 60,
                    "exposure_duration_seconds": 180,
                    "scheduled_start_utc": "2026-12-23T01:05:00Z",
                },
                "decision_cutoff_utc": "2026-12-23T00:50:00Z",
                "plan_mode": "simulation",
            },
        )
        modes_a = a["worlds"][0]["sites"]["st-johns"]["modes"]
        self.assertEqual(modes_a["continuous_recording"]["status"], "pass")
        self.assertEqual(modes_a["scheduled_exposure"]["status"], "fail")
        _assert_adr0002_and_privacy(a, context="short-opening-aligned")

        # Case B: Shifted 120s opening (01:05Z..01:07Z) vs scheduled start 01:10Z.
        b = _post_json(
            client,
            EP_EVENT_SUCCESS,
            {
                "openings": [{
                    "world_id": "short-shifted",
                    "member_id": 0,
                    "member_label": "member-00",
                    "weight": "1",
                    "sites": {
                        "st-johns": {
                            "access_status": "open",
                            "clear_intervals": [{"start_utc": "2026-12-23T01:05:00Z", "end_utc": "2026-12-23T01:07:00Z"}],
                        }
                    },
                }],
                "event_visibility": {
                    "event_class": "planets",
                    "event_id": "jup-shifted",
                    "evidence_kind": "simulation",
                    "release_utc": "2026-12-22T18:00:00Z",
                    "received_utc": "2026-12-23T00:10:00Z",
                    "expires_utc": EXPIRES_VALID_UTC,
                    "sites": {
                        "st-johns": {"status": "available", "intervals": [{"start_utc": "2026-12-23T01:00:00Z", "end_utc": "2026-12-23T01:30:00Z"}]},
                    },
                },
                "session": {
                    "window_start_utc": "2026-12-23T01:00:00Z",
                    "window_end_utc": "2026-12-23T01:30:00Z",
                    "recording_duration_seconds": 90,
                    "exposure_duration_seconds": 60,
                    "scheduled_start_utc": "2026-12-23T01:10:00Z",
                },
                "decision_cutoff_utc": "2026-12-23T00:50:00Z",
                "plan_mode": "simulation",
            },
        )
        modes_b = b["worlds"][0]["sites"]["st-johns"]["modes"]
        self.assertEqual(modes_b["continuous_recording"]["status"], "pass")
        self.assertEqual(modes_b["scheduled_exposure"]["status"], "fail")
        self.assertEqual(modes_b["scheduled_exposure"]["reason"], "scheduled_exposure_missed_opening")

        # Dropped-frame anti-inflation: 40 clear + 24 hard cloudy -> drop 10 hard cloudy members.
        # Lower bound MUST remain 40/64 (never inflated to 40/54) with missing_mass 10/64.
        with tempfile.TemporaryDirectory() as td:
            cache, selectors = _build_weather_cache(Path(td), expires_utc=EXPIRES_VALID_UTC)
            try:
                app_ai = create_app()
                app_ai.state.event_index = _build_event_index(expires_utc=EXPIRES_VALID_UTC)
                app_ai.state.provider_cache_policy = cache
                c_ai = TestClient(app_ai)
                req = _post_json(
                    c_ai,
                    EP_LIVE_REQUEST,
                    {"plan": _make_plan(), "weather_selectors": selectors, "now_utc": CUTOFF_UTC},
                )

                def _baseline_fill(m, site_id, t):
                    return (0.0, 0.0, 0.0, 0.0) if m < 40 else (1.0, 1.0, 1.0, 1.0)

                def _dropped_fill(m, site_id, t):
                    if m < 40:
                        return (0.0, 0.0, 0.0, 0.0)
                    if m < 50:
                        return (None, None, None, None)
                    return (1.0, 1.0, 1.0, 1.0)

                base_sc = _post_json(
                    c_ai,
                    EP_LIVE_SCENARIOS,
                    {"live_request": req, "wn3_result": _make_wn3_result(fill_fn=_baseline_fill), "viewing_direction": None, "now_utc": CUTOFF_UTC},
                )
                drop_sc = _post_json(
                    c_ai,
                    EP_LIVE_SCENARIOS,
                    {"live_request": req, "wn3_result": _make_wn3_result(fill_fn=_dropped_fill), "viewing_direction": None, "now_utc": CUTOFF_UTC},
                )
                self.assertEqual(base_sc["coverage"]["paired_missing_mass"]["exact"], "0/1")
                self.assertEqual(drop_sc["coverage"]["paired_missing_mass"]["exact"], "5/32")  # 10/64
                drop_stj = drop_sc["sites"]["st-johns"]["weather_coverage"]
                self.assertEqual(drop_stj["score_bounds"]["lower_exact"], "5/8")  # 40/64
                self.assertEqual(drop_stj["missing_mass"]["exact"], "5/32")  # 10/64
                self.assertFalse(drop_stj["renormalization_applied"])
                self.assertFalse(drop_sc["coverage"]["renormalization_applied"])
                pair_lo = Fraction(drop_sc["paired_comparisons"][0]["combined_difference_bounds"]["lower_exact"])
                self.assertLessEqual(pair_lo, Fraction(0))
            finally:
                pass

    def test_distant_eclipse_zero_download_abstention(self):
        client = TestClient(create_app())
        res = _post_json(
            client,
            EP_LIVE_DECISION,
            {
                "decision_cutoff_utc": CUTOFF_UTC,
                "as_of_utc": CUTOFF_UTC,
                "common_window": {"start_utc": "2027-06-01T14:00:00Z", "end_utc": "2027-06-01T17:00:00Z"},
                "evidence_kind": "provider",
                "plan_mode": "live_plan",
                "options": [
                    {"policy_id": "home", "site_id": "st-johns", "kind": "stay", "access_status": "verified_open", "evidence_kind": "provider"},
                    {"policy_id": "drive", "site_id": "whitbourne", "kind": "drive", "access_status": "verified_open", "evidence_kind": "provider"},
                ],
                "schedule_request": {
                    "event_id": "synthetic-distant-eclipse-2027",
                    "event_class": "eclipse",
                    "valid_start_utc": "2027-06-01T14:00:00Z",
                    "valid_end_utc": "2027-06-01T17:00:00Z",
                    "now_utc": CUTOFF_UTC,
                    "decision_cutoff_utc": CUTOFF_UTC,
                    "site_ids": ["st-johns", "whitbourne"],
                    "offline": False,
                },
            },
        )
        self.assertEqual(res["action"], "abstain")
        self.assertEqual(res["weather_schedule_state"], "distant")
        self.assertFalse(res["weather_schedule"]["download_permitted"])
        self.assertEqual(res["weather_schedule"]["network_fetches"], 0)
        self.assertFalse(res["weather_schedule"]["invented_weather"])
        self.assertEqual(res["weather_schedule"]["next_useful_check_local"]["zone"], "NDT")
        self.assertEqual(res["weather_schedule"]["next_useful_check_local"]["offset"], "-02:30")
        self.assertIsNone(res["winner_site_id"])
        _assert_adr0002_and_privacy(res, context="distant-eclipse")

    def test_retained_m5_wn3_sqlite_parity_if_present(self):
        """Cross-check live scenario pipeline directly against immutable m5-wn3.sqlite when present."""
        db_path = Path.home() / ".local/state/advancedWeather/m5-wn3.sqlite"
        if not db_path.exists():
            self.skipTest("Local m5-wn3.sqlite archive not present.")

        with closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro&immutable=1", uri=True)) as db:
            rows = db.execute("SELECT revision, run, metadata FROM snapshots").fetchall()
            full_pin = None
            for rev, run, meta_raw in rows:
                meta = json.loads(meta_raw)
                leads = db.execute(
                    "SELECT DISTINCT samples.lead FROM snapshot_bands "
                    "JOIN samples ON samples.band = snapshot_bands.band "
                    "WHERE snapshot_bands.revision = ?",
                    (rev,),
                ).fetchall()
                if len(leads) == 360:
                    receipt = db.execute(
                        "SELECT MAX(bands.receipt) FROM snapshot_bands "
                        "JOIN bands ON bands.id = snapshot_bands.band "
                        "WHERE snapshot_bands.revision = ?",
                        (rev,),
                    ).fetchone()[0]
                    full_pin = (rev, run, meta, receipt)
                    break

        if full_pin is None:
            self.skipTest("Complete 360-lead pin not found in m5-wn3.sqlite.")
        rev, run, meta, receipt = full_pin
        if datetime.fromisoformat(meta["expires"]) <= datetime.now(timezone.utc):
            self.skipTest("Local m5-wn3.sqlite pin expired.")

        run_dt = datetime.fromisoformat(run)
        start_utc = (run_dt + timedelta(hours=17)).isoformat().replace("+00:00", "Z")
        end_utc = (run_dt + timedelta(hours=18)).isoformat().replace("+00:00", "Z")
        receipt_utc = datetime.fromisoformat(receipt).isoformat().replace("+00:00", "Z")
        sites = tuple(CandidateSite(c["alias"], c["id"]) for c in meta["cells"])

        with tempfile.TemporaryDirectory() as td:
            cache, _ = _build_weather_cache(Path(td), expires_utc=EXPIRES_VALID_UTC)
            try:
                app = create_app()
                app.state.event_index = _build_event_index(expires_utc=EXPIRES_VALID_UTC)
                app.state.provider_cache_policy = cache
                client = TestClient(app)
                plan = _make_plan(
                    cutoff_utc=receipt_utc,
                    start_utc=start_utc,
                    end_utc=end_utc,
                    candidate_sites=[s.site_id for s in sites],
                )
                req = _post_json(client, EP_LIVE_REQUEST, {"plan": plan, "now_utc": receipt_utc})
                res = build_scenarios_from_retained_wn3(
                    db_path,
                    live_request=req,
                    run_utc=run_dt.isoformat().replace("+00:00", "Z"),
                    revision=rev,
                    sites=sites,
                    valid_start_utc=start_utc,
                    valid_end_utc=end_utc,
                    decision_cutoff_utc=receipt_utc,
                    viewing_direction=None,
                    cloud_reconciliation="exact",
                    now_utc=receipt_utc,
                )
                parity = compare_with_m5_replay(res, baseline=M5_REPLAY_BASELINE_751)
                self.assertTrue(parity["exact_parity"], f"Parity mismatch: {parity}")
                self.assertEqual(res["coverage"]["eligible_by_site"], {"st-johns": 116, "whitbourne": 106})
                self.assertEqual(res["coverage"]["paired_complete_members"], 36)
                self.assertEqual(res["coverage"]["paired_missing_members"], 28)
                _assert_adr0002_and_privacy(res, context="retained-m5-sqlite-parity")
            finally:
                pass


if __name__ == "__main__":
    unittest.main()
