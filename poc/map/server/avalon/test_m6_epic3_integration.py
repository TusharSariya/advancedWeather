"""Combined integration tests for M6.3 Epic #819.

Exercises all four merged M6.3 modules together over one shared private SQLite
``ProviderCachePolicy`` database at $0 spend with offline/local inputs only:

- ``provider_cache_policy.py`` (#828): private WAL DB, single-flight lock,
  durable budget ledger ($0 default / $20 M6 max cap), pre-network rejections,
  ADR 0001 cutoff filtering, and ADR 0002 provenance/fidelity guards.
- ``wn3_refresh.py`` (#834): 64-member native trajectories, exact missing mass
  (``k/64``), no ensemble-mean substitution, and immutable read-only M5 replay
  comparison (``m5-wn3.sqlite`` when present + deterministic baseline).
- ``hrdps_refresh.py`` (#835): cycle rollover across partial newer cycles, final
  published lead boundary (lead 48 vs 49), and precipitation negative-rate guard.
- ``weather_check_schedule.py`` (#838): distant eclipse zero-download guarantee,
  exact ``America/St_Johns`` next useful check (NST & NDT), entering-range
  progression, offline snapshot age, expired-source handling with no stale
  recommendation surviving, and comparison vs pinned M5 replay.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
import stat
import tempfile
import threading
import unittest

from fastapi.testclient import TestClient

from poc.map.server.app import create_app

from .hrdps_refresh import (
    DEFAULT_HRDPS_PRICING,
    DEFAULT_HRDPS_RIGHTS,
    HRDPS_PROVIDER_ID,
    compute_precip_step,
    hrdps_next_useful_check,
    make_layer_record_bytes,
    parse_cycle_manifest,
    refresh_hrdps_for_window,
)
from .observing_plan import build_observing_plan
from .provider_cache_policy import (
    CacheKey,
    FetchResult,
    PROBABILITY_CLAIM_STATUS,
    PricingDeclaration,
    ProviderCachePolicy,
    TransferRejectedError,
    TransferRequest,
    TransferRights,
)
from .weather_check_schedule import (
    compare_schedule_with_pinned_replay,
    evaluate_weather_check_schedule,
)
from .wn3_refresh import (
    ALLOWED_FIELD_UNITS,
    CANONICAL_FIELD_UNITS,
    CandidateSite,
    FIELDS as WN3_FIELDS,
    M6_MAX_COST_USD,
    MEMBERS,
    PROVIDER_ID as WN3_PROVIDER_ID,
    PUBLIC_TOWN_CELLS,
    WN3EventWindow,
    WN3RefreshError,
    bounded_wn3_ceilings,
    compare_with_pinned_baseline,
    encode_slice_payload,
    read_retained_wn3_slice,
    refresh_wn3_candidates,
)

ST_JOHNS = CandidateSite("st-johns", PUBLIC_TOWN_CELLS["st-johns"])
WHITBOURNE = CandidateSite("whitbourne", PUBLIC_TOWN_CELLS["whitbourne"])
DEFAULT_SITES = (ST_JOHNS, WHITBOURNE)

SYNTH_RIGHTS = TransferRights(
    licence="synthetic-local-integration-fixture",
    store_allowed=True,
    share_allowed=False,
    attribution="Synthetic offline integration fixture",
)
FREE_PRICING = PricingDeclaration(
    pricing_model="free_public",
    currency="USD",
    unit_rate_usd=0,
    unit="request",
    estimated_cost_usd=0,
    pricing_evidence="Synthetic offline integration fixture ($0 USD)",
)
LOCAL_RETAINED_DB = Path.home() / ".local/state/advancedWeather/m5-wn3.sqlite"


def _make_wn3_slice_fetcher(
    received_utc: str,
    *,
    expires_utc: str,
    revision: str | None = None,
    drop_member_at_site: dict[tuple[str, str], set[int]] | None = None,
    calls: list[tuple[str, str, list[int]]] | None = None,
    lock: threading.Lock | None = None,
    barrier_event: threading.Event | None = None,
    started_event: threading.Event | None = None,
    evidence_kind: str = "simulation",
):
    drop_map = drop_member_at_site or {}

    def _fetch(site: CandidateSite, field: str, window: WN3EventWindow) -> FetchResult:
        if lock is not None:
            with lock:
                if calls is not None:
                    calls.append((site.site_id, field, list(window.leads)))
        elif calls is not None:
            calls.append((site.site_id, field, list(window.leads)))
        if started_event is not None:
            started_event.set()
        if barrier_event is not None:
            barrier_event.wait(timeout=5.0)
        dropped = drop_map.get((site.site_id, field), set())
        base = 0.25 if field.endswith("cloud_cover") else 274.0
        member_values = {
            m: [
                None if m in dropped else round(base + 0.002 * m + 0.01 * idx, 5)
                for idx in range(len(window.valid_times_utc))
            ]
            for m in MEMBERS
        }
        eff_rev = revision or (window.run_utc.replace("-", "").replace(":", "")[:11] + "Z")
        payload = encode_slice_payload(
            site=site,
            field=field,
            units=CANONICAL_FIELD_UNITS[field],
            run_utc=window.run_utc,
            revision=eff_rev,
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
    layers: dict[str, list[int]] | None = None,
    release_utc: str | None = None,
    revision: str | None = None,
):
    default_leads = list(range(0, 49))
    doc = {
        "init_utc": init_utc,
        "release_utc": release_utc or init_utc,
        "received_utc": received_utc,
        "expires_utc": expires_utc,
        "revision": revision or (init_utc.replace("-", "").replace(":", "")[:11] + "Z"),
        "layers": layers
        or {
            "cloud_total": default_leads,
            "cloud_low": default_leads,
            "cloud_mid": default_leads,
            "cloud_high": default_leads,
        },
    }
    return parse_cycle_manifest(doc)


def _make_hrdps_fetcher(
    received_utc: str,
    *,
    expires_utc: str,
    spatial_footprint: str = "st-johns",
    calls: list[tuple[str, str, int]] | None = None,
    evidence_kind: str = "simulation",
):
    def _fetch(spec, manifest, lead: int) -> FetchResult:
        if calls is not None:
            calls.append((manifest.revision, spec.layer_id, lead))
        valid_utc = manifest.valid_utc_for_lead(lead)
        val = 15.0 + (lead % 10) if spec.native_units == "%" else 273.15
        payload = make_layer_record_bytes(
            layer_id=spec.layer_id,
            init_utc=manifest.init_utc,
            valid_utc=valid_utc,
            spatial_footprint=spatial_footprint,
            value=val,
            units=spec.native_units,
            accum_start_utc=manifest.init_utc if spec.layer_id == "precipitation" else None,
            accum_end_utc=valid_utc if spec.layer_id == "precipitation" else None,
            evidence_kind=evidence_kind,
            quality_flag="valid",
        )
        return FetchResult(
            payload=payload,
            received_utc=received_utc,
            release_utc=manifest.release_utc,
            expires_utc=expires_utc,
            actual_bytes=len(payload),
            actual_cost_usd=0,
            units=spec.native_units,
        )

    return _fetch


class M6Epic3IntegrationTests(unittest.TestCase):
    """End-to-end integration tests for Epic #819 (M6.3)."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.private_dir = Path(self._tmp.name) / "private-epic3"
        self.db_path = self.private_dir / "epic3-cache.sqlite"
        self.policy = ProviderCachePolicy(
            self.db_path,
            ceilings=bounded_wn3_ceilings(
                max_requests=256,
                max_bytes=64 * 1024 * 1024,
                max_cost_usd=0,
            ),
        )

    def test_distant_eclipse_zero_downloads_and_exact_next_check_nst_ndt(self) -> None:
        def _explode(*_args, **_kwargs):
            raise AssertionError("Network transport MUST NOT be called for distant eclipse")

        # 2027-08-02 eclipse checked on 2026-12-23 NST -> entry times in July 2027 NDT (-02:30).
        sched = evaluate_weather_check_schedule(
            valid_start_utc="2027-08-02T09:00:00Z",
            valid_end_utc="2027-08-02T12:00:00Z",
            now_utc="2026-12-23T21:00:00Z",
            event_id="eclipse-2027-08-02",
            event_class="eclipse",
            site_ids=("st-johns", "whitbourne"),
            policy=self.policy,
            wn3_fetch=_explode,
            hrdps_fetch=_explode,
            ovation_fetch=_explode,
            evidence_kind="simulation",
        )
        self.assertEqual(sched["state"], "distant")
        self.assertFalse(sched["download_permitted"])
        self.assertFalse(sched["invented_weather"])
        self.assertFalse(sched["silent_fallback_permitted"])
        self.assertEqual(sched["probability_claim_status"], PROBABILITY_CLAIM_STATUS)
        self.assertEqual(sched["totals"]["network_fetches"], 0)
        self.assertEqual(sched["totals"]["network_attempts"], 0)
        self.assertNotIn("ovation", sched["providers"])

        # WN3 enters range 15 days prior; HRDPS enters range 48 h prior (both NDT -02:30).
        self.assertEqual(sched["next_useful_check_utc"], "2027-07-18T09:00:00Z")
        self.assertEqual(sched["next_useful_check_local"]["iso"], "2027-07-18T06:30:00-02:30")
        self.assertEqual(sched["next_useful_check_local"]["zone"], "NDT")
        self.assertEqual(sched["providers"]["wn3"]["coverage_state"], "distant")
        self.assertEqual(sched["providers"]["hrdps"]["coverage_state"], "distant")
        self.assertEqual(
            sched["providers"]["hrdps"]["next_useful_check_local"]["iso"],
            "2027-07-31T06:30:00-02:30",
        )
        # Private DB path must not leak.
        self.assertNotIn(str(self.db_path), json.dumps(sched))

        # Check NST season entry (2026-08-12 eclipse checked 2026-01-15 NST -> 2026-07-28 NDT).
        # Plus verify a winter eclipse (2027-01-20 checked 2026-12-23 -> 2027-01-05 NST -03:30).
        winter_sched = evaluate_weather_check_schedule(
            valid_start_utc="2027-01-20T01:30:00Z",
            valid_end_utc="2027-01-20T02:30:00Z",
            now_utc="2026-12-23T21:00:00Z",
            event_id="winter-event-2027-01-20",
            event_class="eclipse",
            site_ids=("st-johns", "whitbourne"),
            policy=self.policy,
            wn3_fetch=_explode,
            hrdps_fetch=_explode,
            evidence_kind="simulation",
        )
        self.assertEqual(winter_sched["state"], "distant")
        self.assertEqual(winter_sched["next_useful_check_utc"], "2027-01-05T01:30:00Z")
        self.assertEqual(winter_sched["next_useful_check_local"]["iso"], "2027-01-04T22:00:00-03:30")
        self.assertEqual(winter_sched["next_useful_check_local"]["zone"], "NST")
        self.assertEqual(winter_sched["totals"]["network_fetches"], 0)

    def test_entering_range_shared_db_reuse_wn3_missing_mass_and_hrdps_rollover(self) -> None:
        event_start = "2027-01-03T18:00:00Z"
        event_end = "2027-01-03T19:00:00Z"

        # 1. -30d: distant -> 0 downloads.
        wn3_calls: list[tuple[str, str, list[int]]] = []
        hrdps_calls: list[tuple[str, str, int]] = []
        s_distant = evaluate_weather_check_schedule(
            valid_start_utc=event_start,
            valid_end_utc=event_end,
            now_utc="2026-12-04T18:00:00Z",
            event_id="jan-2027-plan",
            event_class="eclipse",
            site_ids=("st-johns", "whitbourne"),
            policy=self.policy,
            wn3_fields=("total_cloud_cover",),
            wn3_run_utc="2026-12-04T12:00:00Z",
            wn3_fetch=_make_wn3_slice_fetcher(
                "2026-12-04T16:00:00Z",
                expires_utc="2026-12-11T16:00:00Z",
                calls=wn3_calls,
            ),
            hrdps_layers=("cloud_total",),
            hrdps_manifests=[],
            hrdps_fetch=_make_hrdps_fetcher(
                "2026-12-04T16:00:00Z",
                expires_utc="2026-12-06T16:00:00Z",
                calls=hrdps_calls,
            ),
            evidence_kind="simulation",
        )
        self.assertEqual(s_distant["state"], "distant")
        self.assertEqual(len(wn3_calls), 0)
        self.assertEqual(len(hrdps_calls), 0)

        # 2. -10d: overlapping (WN3 in range with 1 member removed at whitbourne; HRDPS distant).
        wn3_drop_one = _make_wn3_slice_fetcher(
            "2026-12-24T17:00:00Z",
            expires_utc="2027-01-05T17:00:00Z",
            drop_member_at_site={("whitbourne", "total_cloud_cover"): {17}},
            calls=wn3_calls,
        )
        s_overlap = evaluate_weather_check_schedule(
            valid_start_utc=event_start,
            valid_end_utc=event_end,
            now_utc="2026-12-24T18:00:00Z",
            event_id="jan-2027-plan",
            event_class="eclipse",
            site_ids=("st-johns", "whitbourne"),
            policy=self.policy,
            wn3_fields=("total_cloud_cover",),
            wn3_run_utc="2026-12-24T12:00:00Z",
            wn3_revision="20261224T12Z",
            wn3_fetch=wn3_drop_one,
            wn3_expires_utc="2027-01-05T17:00:00Z",
            hrdps_layers=("cloud_total",),
            hrdps_manifests=[],
            hrdps_fetch=_make_hrdps_fetcher(
                "2026-12-24T17:00:00Z",
                expires_utc="2026-12-26T17:00:00Z",
                calls=hrdps_calls,
            ),
            evidence_kind="simulation",
        )
        self.assertEqual(s_overlap["state"], "overlapping")
        self.assertEqual(s_overlap["providers"]["wn3"]["coverage_state"], "in_range")
        self.assertEqual(s_overlap["providers"]["hrdps"]["coverage_state"], "distant")
        self.assertEqual(len(wn3_calls), 2)
        self.assertEqual(len(hrdps_calls), 0)
        wn3_summary = s_overlap["providers"]["wn3"]["refresh"]
        self.assertEqual(wn3_summary["paired_complete_members"], 63)
        self.assertEqual(wn3_summary["missing_mass"], "1/64")

        # Confirm direct WN3 adapter output never substitutes ensemble mean.
        direct_wn3 = refresh_wn3_candidates(
            self.policy,
            window=WN3EventWindow(
                run_utc="2026-12-24T12:00:00Z",
                valid_start_utc=event_start,
                valid_end_utc=event_end,
                decision_cutoff_utc="2026-12-24T18:00:00Z",
            ),
            sites=DEFAULT_SITES,
            fields=("total_cloud_cover",),
            revision="20261224T12Z",
            fetch_slice=wn3_drop_one,
            expires_utc="2027-01-05T17:00:00Z",
            pricing=FREE_PRICING,
            rights=SYNTH_RIGHTS,
            evidence_kind="simulation",
            now_utc="2026-12-24T18:00:00Z",
        )
        self.assertEqual(direct_wn3["cache"]["network_fetches"], 0)
        self.assertEqual(direct_wn3["cache"]["cache_hits"], 2)
        self.assertEqual(direct_wn3["member_identity"]["paired_complete_members"], 63)
        self.assertEqual(direct_wn3["member_identity"]["missing_mass"]["exact"], "1/64")
        self.assertFalse(direct_wn3["ensemble_mean_substituted"])
        self.assertFalse(direct_wn3["statistics"]["is_native_trajectory"])
        self.assertIsNone(
            direct_wn3["statistics"]["by_site"]["whitbourne"]["total_cloud_cover"][event_start][
                "complete_ensemble_mean"
            ]
        )

        # 3. -24h: both WN3 and HRDPS in range over the SAME private SQLite DB.
        # Partial newer HRDPS 12Z covers lead 6 (18Z) only -> must roll over to 06Z for 19Z (lead 13).
        m_06z = _make_hrdps_manifest(
            "2027-01-02T06:00:00Z",
            "2027-01-02T09:00:00Z",
            "2027-01-05T09:00:00Z",
            layers={"cloud_total": list(range(0, 49))},
            revision="20270102T06Z",
        )
        m_12z_partial = _make_hrdps_manifest(
            "2027-01-02T12:00:00Z",
            "2027-01-02T15:00:00Z",
            "2027-01-05T15:00:00Z",
            layers={"cloud_total": list(range(0, 31))},  # ends at 2027-01-03T18:00Z, omits 19:00Z
            revision="20270102T12Z",
        )
        wn3_calls_24h: list[tuple[str, str, list[int]]] = []
        hrdps_calls_24h: list[tuple[str, str, int]] = []
        s_in_range = evaluate_weather_check_schedule(
            valid_start_utc=event_start,
            valid_end_utc=event_end,
            now_utc="2027-01-02T18:00:00Z",
            event_id="jan-2027-plan",
            event_class="eclipse",
            site_ids=("st-johns", "whitbourne"),
            policy=self.policy,
            wn3_fields=("total_cloud_cover",),
            wn3_run_utc="2027-01-02T12:00:00Z",
            wn3_revision="20270102T12Z",
            wn3_fetch=_make_wn3_slice_fetcher(
                "2027-01-02T17:00:00Z",
                expires_utc="2027-01-10T17:00:00Z",
                calls=wn3_calls_24h,
            ),
            wn3_expires_utc="2027-01-10T17:00:00Z",
            hrdps_layers=("cloud_total",),
            hrdps_manifests=[m_06z, m_12z_partial],
            hrdps_fetch=_make_hrdps_fetcher(
                "2027-01-02T17:00:00Z",
                expires_utc="2027-01-05T17:00:00Z",
                calls=hrdps_calls_24h,
            ),
            evidence_kind="simulation",
        )
        self.assertEqual(s_in_range["state"], "in_range")
        self.assertEqual(s_in_range["providers"]["wn3"]["refresh"]["paired_complete_members"], 64)
        self.assertEqual(s_in_range["providers"]["hrdps"]["refresh"]["rollover_slots"], 1)
        self.assertEqual(len(wn3_calls_24h), 2)
        self.assertEqual(
            sorted(hrdps_calls_24h),
            [("20270102T06Z", "cloud_total", 37), ("20270102T12Z", "cloud_total", 30)],
        )

        # 4. Repeat after reopening a FRESH ProviderCachePolicy instance -> 0 fetches!
        reopened = ProviderCachePolicy(
            self.db_path,
            ceilings=bounded_wn3_ceilings(max_requests=256, max_bytes=64 * 1024 * 1024, max_cost_usd=0),
        )
        wn3_calls_repeat: list[tuple[str, str, list[int]]] = []
        hrdps_calls_repeat: list[tuple[str, str, int]] = []
        s_repeat = evaluate_weather_check_schedule(
            valid_start_utc=event_start,
            valid_end_utc=event_end,
            now_utc="2027-01-02T18:05:00Z",
            event_id="jan-2027-plan",
            event_class="eclipse",
            site_ids=("st-johns", "whitbourne"),
            policy=reopened,
            wn3_fields=("total_cloud_cover",),
            wn3_run_utc="2027-01-02T12:00:00Z",
            wn3_revision="20270102T12Z",
            wn3_fetch=_make_wn3_slice_fetcher(
                "2027-01-02T17:00:00Z",
                expires_utc="2027-01-10T17:00:00Z",
                calls=wn3_calls_repeat,
            ),
            wn3_expires_utc="2027-01-10T17:00:00Z",
            hrdps_layers=("cloud_total",),
            hrdps_manifests=[m_06z, m_12z_partial],
            hrdps_fetch=_make_hrdps_fetcher(
                "2027-01-02T17:00:00Z",
                expires_utc="2027-01-05T17:00:00Z",
                calls=hrdps_calls_repeat,
            ),
            evidence_kind="simulation",
        )
        self.assertEqual(s_repeat["state"], "in_range")
        self.assertEqual(s_repeat["totals"]["network_fetches"], 0)
        self.assertEqual(len(wn3_calls_repeat), 0)
        self.assertEqual(len(hrdps_calls_repeat), 0)

        # 5. HRDPS final published lead boundary (lead 48 available, lead 49 out of coverage).
        boundary_res = refresh_hrdps_for_window(
            reopened,
            [m_06z],
            spatial_footprint="st-johns",
            window_start_utc="2027-01-04T06:00:00Z",  # lead 48
            window_end_utc="2027-01-04T07:00:00Z",    # lead 49
            fetch_layer=_make_hrdps_fetcher("2027-01-02T09:00:00Z", expires_utc="2027-01-05T09:00:00Z"),
            layers=("cloud_total",),
            now_utc="2027-01-02T18:05:00Z",
            decision_cutoff_utc="2027-01-02T18:05:00Z",
            evidence_kind="simulation",
        )
        self.assertEqual(boundary_res["summary"]["available_slots"], 1)
        self.assertEqual(boundary_res["summary"]["out_of_coverage_count"], 1)
        slots_by_valid = {
            s["valid_utc"]: s for s in boundary_res["layers"]["cloud_total"]
        }
        self.assertEqual(slots_by_valid["2027-01-04T06:00:00Z"]["status"], "available")
        self.assertEqual(slots_by_valid["2027-01-04T07:00:00Z"]["status"], "unavailable")
        self.assertEqual(
            slots_by_valid["2027-01-04T07:00:00Z"]["reason"], "beyond_final_published_lead"
        )
        nxt_elapsed = hrdps_next_useful_check("2027-01-04T07:00:00Z", "2027-01-02T18:05:00Z")
        self.assertEqual(nxt_elapsed["release_latency_status"], "estimated_release_elapsed_not_sla")
        nxt_future = hrdps_next_useful_check("2027-01-05T07:00:00Z", "2027-01-02T18:05:00Z")
        self.assertEqual(nxt_future["release_latency_status"], "estimated_from_cycle_cadence_not_sla")

        # 6. HRDPS precipitation negative-rate guard (reset & missing prior never produce negative rates).
        reset_step = compute_precip_step(
            current={
                "value": 0.2,
                "units": "kg m**-2",
                "accum_start_utc": "2027-01-02T06:00:00Z",
                "accum_end_utc": "2027-01-02T12:00:00Z",
            },
            previous={
                "value": 1.5,
                "units": "kg m**-2",
                "accum_start_utc": "2027-01-02T06:00:00Z",
                "accum_end_utc": "2027-01-02T11:00:00Z",
            },
        )
        self.assertEqual(reset_step["status"], "unavailable")
        self.assertEqual(reset_step["reason"], "non_monotonic_accumulation_reset")
        self.assertIsNone(reset_step["rate_mm_per_hour"])
        missing_prior = compute_precip_step(
            current={
                "value": 1.0,
                "units": "kg m**-2",
                "accum_start_utc": "2027-01-02T06:00:00Z",
                "accum_end_utc": "2027-01-02T12:00:00Z",
            },
            previous=None,
        )
        self.assertEqual(missing_prior["status"], "unavailable")
        self.assertIsNone(missing_prior["step_mm"])

    def test_concurrent_identical_reads_share_single_fetch_and_private_wal(self) -> None:
        # Check private dir/file modes and WAL journal mode.
        self.assertEqual(stat.S_IMODE(self.private_dir.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(self.db_path.stat().st_mode), 0o600)
        with closing(sqlite3.connect(self.db_path)) as conn:
            self.assertEqual(conn.execute("PRAGMA journal_mode").fetchone()[0].lower(), "wal")

        # 8 concurrent identical calls share exactly 1 fetch via single-flight lock.
        callers = 8
        barrier = threading.Barrier(callers)
        started = threading.Event()
        release = threading.Event()
        lock = threading.Lock()
        fetch_count = 0

        key = CacheKey(
            provider_id=WN3_PROVIDER_ID,
            product_id="res_0p1",
            spatial_footprint="wn3-cell-4956673-st-johns",
            field="total_cloud_cover",
            member_id="members-00-63",
            revision="rev-singleflight",
            release_utc="2026-12-23T18:00:00Z",
            valid_start_utc="2026-12-23T21:00:00Z",
            valid_end_utc="2026-12-23T22:00:00Z",
        )
        req = TransferRequest(
            key=key,
            expires_utc="2026-12-30T03:22:10Z",
            estimated_bytes=2048,
            pricing=FREE_PRICING,
            rights=SYNTH_RIGHTS,
            units="%",
            evidence_kind="simulation",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
        )

        def _slow_fetch() -> FetchResult:
            nonlocal fetch_count
            with lock:
                fetch_count += 1
            started.set()
            release.wait(timeout=5.0)
            return FetchResult(
                payload=b'{"synthetic":true}',
                received_utc="2026-12-23T20:30:00Z",
                units="%",
            )

        def _worker(_idx: int):
            barrier.wait(timeout=5.0)
            return self.policy.get_or_fetch(req, _slow_fetch, now_utc="2026-12-23T21:00:00Z")

        with ThreadPoolExecutor(max_workers=callers) as pool:
            futs = [pool.submit(_worker, i) for i in range(callers)]
            self.assertTrue(started.wait(timeout=5.0))
            release.set()
            results = [f.result(timeout=5.0) for f in futs]

        self.assertEqual(fetch_count, 1)
        self.assertEqual(sum(r.network_fetches for r in results), 1)
        self.assertGreaterEqual(sum(1 for r in results if r.shared_inflight), 1)

        # Immediate repeat hits SQLite with 0 fetches.
        repeat = self.policy.get_or_fetch(req, _slow_fetch, now_utc="2026-12-23T21:00:00Z")
        self.assertEqual(repeat.network_fetches, 0)
        self.assertTrue(repeat.from_cache)

        # Concurrent WN3 candidate refreshes share 1 fetch per (site, field) slice.
        wn3_calls: list[tuple[str, str, list[int]]] = []
        wn3_lock = threading.Lock()
        wn3_started = threading.Event()
        wn3_release = threading.Event()
        wn3_fetch = _make_wn3_slice_fetcher(
            "2026-12-23T20:30:00Z",
            expires_utc="2026-12-30T03:22:10Z",
            revision="rev-wn3-sf",
            calls=wn3_calls,
            lock=wn3_lock,
            started_event=wn3_started,
            barrier_event=wn3_release,
        )
        win = WN3EventWindow(
            run_utc="2026-12-22T18:00:00Z",
            valid_start_utc="2026-12-23T21:00:00Z",
            valid_end_utc="2026-12-23T22:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
        )
        w_barrier = threading.Barrier(4)

        def _wn3_worker(_idx: int):
            w_barrier.wait(timeout=5.0)
            return refresh_wn3_candidates(
                self.policy,
                window=win,
                sites=(ST_JOHNS,),
                fields=("total_cloud_cover",),
                revision="rev-wn3-sf",
                fetch_slice=wn3_fetch,
                expires_utc="2026-12-30T03:22:10Z",
                pricing=FREE_PRICING,
                rights=SYNTH_RIGHTS,
                evidence_kind="simulation",
                now_utc="2026-12-23T21:00:00Z",
            )

        with ThreadPoolExecutor(max_workers=4) as pool:
            futs = [pool.submit(_wn3_worker, i) for i in range(4)]
            self.assertTrue(wn3_started.wait(timeout=5.0))
            wn3_release.set()
            w_results = [f.result(timeout=5.0) for f in futs]

        self.assertEqual(len(wn3_calls), 1)
        self.assertEqual(sum(r["cache"]["network_fetches"] for r in w_results), 1)

    def test_budget_ceilings_unpriced_expired_and_revoked_rejected_pre_network(self) -> None:
        self.assertEqual(M6_MAX_COST_USD, Decimal("20"))
        with self.assertRaises(WN3RefreshError) as cap_ctx:
            bounded_wn3_ceilings(max_cost_usd=25)
        self.assertEqual(cap_ctx.exception.code, "cost_ceiling_exceeds_m6_cap")

        calls = 0

        def _spy() -> FetchResult:
            nonlocal calls
            calls += 1
            return FetchResult(payload=b"{}", received_utc="2026-12-23T20:00:00Z", units="%")

        base_key = CacheKey(
            provider_id=WN3_PROVIDER_ID,
            product_id="res_0p1",
            spatial_footprint="wn3-cell-4956673-st-johns",
            field="total_cloud_cover",
            member_id="members-00-63",
            revision="rev-gate-test",
            release_utc="2026-12-23T18:00:00Z",
            valid_start_utc="2026-12-23T21:00:00Z",
            valid_end_utc="2026-12-23T22:00:00Z",
        )

        # 1. Default $0 ceiling rejects priced transfer pre-network.
        priced_1 = PricingDeclaration(
            pricing_model="priced",
            currency="USD",
            unit_rate_usd="12",
            unit="slice",
            estimated_cost_usd="12",
            pricing_evidence="Synthetic rate card",
        )
        with self.assertRaises(TransferRejectedError) as ctx:
            self.policy.get_or_fetch(
                TransferRequest(
                    key=base_key,
                    expires_utc="2026-12-30T00:00:00Z",
                    estimated_bytes=1024,
                    pricing=priced_1,
                    rights=SYNTH_RIGHTS,
                    units="%",
                    evidence_kind="simulation",
                    decision_cutoff_utc="2026-12-23T21:00:00Z",
                ),
                _spy,
                now_utc="2026-12-23T21:00:00Z",
            )
        self.assertEqual(ctx.exception.code, "cost_limit_exceeded")

        # 2. Unpriced transfer rejected pre-network.
        with self.assertRaises(TransferRejectedError) as ctx:
            self.policy.get_or_fetch(
                TransferRequest(
                    key=base_key,
                    expires_utc="2026-12-30T00:00:00Z",
                    estimated_bytes=1024,
                    pricing=PricingDeclaration(
                        pricing_model="unpriced",
                        currency="USD",
                        unit_rate_usd=0,
                        unit="slice",
                        estimated_cost_usd=0,
                    ),
                    rights=SYNTH_RIGHTS,
                    units="%",
                    evidence_kind="simulation",
                    decision_cutoff_utc="2026-12-23T21:00:00Z",
                ),
                _spy,
                now_utc="2026-12-23T21:00:00Z",
            )
        self.assertEqual(ctx.exception.code, "unpriced_transfer")

        # 3. Expired request rejected pre-network.
        with self.assertRaises(TransferRejectedError) as ctx:
            self.policy.get_or_fetch(
                TransferRequest(
                    key=base_key,
                    expires_utc="2026-12-23T20:59:59Z",
                    estimated_bytes=1024,
                    pricing=FREE_PRICING,
                    rights=SYNTH_RIGHTS,
                    units="%",
                    evidence_kind="simulation",
                    decision_cutoff_utc="2026-12-23T21:00:00Z",
                ),
                _spy,
                now_utc="2026-12-23T21:00:00Z",
            )
        self.assertEqual(ctx.exception.code, "expired_request")

        self.assertEqual(calls, 0)

        # 4. Configured $20 ceiling allows $12 then rejects +$10 pre-network ($22 > $20).
        paid_db = Path(self._tmp.name) / "paid-epic3" / "paid.sqlite"
        paid_policy = ProviderCachePolicy(
            paid_db,
            ceilings=bounded_wn3_ceilings(max_requests=10, max_bytes=1024 * 1024, max_cost_usd=20),
        )
        paid_calls = 0

        def _paid_spy() -> FetchResult:
            nonlocal paid_calls
            paid_calls += 1
            return FetchResult(
                payload=b'{"ok":true}',
                received_utc="2026-12-23T20:30:00Z",
                actual_cost_usd=Decimal("12"),
                units="%",
            )

        res_ok = paid_policy.get_or_fetch(
            TransferRequest(
                key=base_key,
                expires_utc="2026-12-30T00:00:00Z",
                estimated_bytes=1024,
                pricing=priced_1,
                rights=SYNTH_RIGHTS,
                units="%",
                evidence_kind="simulation",
                decision_cutoff_utc="2026-12-23T21:00:00Z",
            ),
            _paid_spy,
            now_utc="2026-12-23T21:00:00Z",
        )
        self.assertEqual(res_ok.network_fetches, 1)

        key_2 = CacheKey(
            provider_id=WN3_PROVIDER_ID,
            product_id="res_0p1",
            spatial_footprint="wn3-cell-4949464-whitbourne",
            field="total_cloud_cover",
            member_id="members-00-63",
            revision="rev-gate-test",
            release_utc="2026-12-23T18:00:00Z",
            valid_start_utc="2026-12-23T21:00:00Z",
            valid_end_utc="2026-12-23T22:00:00Z",
        )
        priced_10 = PricingDeclaration(
            pricing_model="priced",
            currency="USD",
            unit_rate_usd="10",
            unit="slice",
            estimated_cost_usd="10",
            pricing_evidence="Synthetic rate card",
        )
        with self.assertRaises(TransferRejectedError) as ctx:
            paid_policy.get_or_fetch(
                TransferRequest(
                    key=key_2,
                    expires_utc="2026-12-30T00:00:00Z",
                    estimated_bytes=1024,
                    pricing=priced_10,
                    rights=SYNTH_RIGHTS,
                    units="%",
                    evidence_kind="simulation",
                    decision_cutoff_utc="2026-12-23T21:00:00Z",
                ),
                _paid_spy,
                now_utc="2026-12-23T21:00:00Z",
            )
        self.assertEqual(ctx.exception.code, "cost_limit_exceeded")
        self.assertEqual(paid_calls, 1)

        # 5. Revoked provider is blocked pre-network.
        paid_policy.revoke_provider(HRDPS_PROVIDER_ID, reason="synthetic_revocation")
        with self.assertRaises(TransferRejectedError) as ctx:
            paid_policy.get_or_fetch(
                TransferRequest(
                    key=CacheKey(
                        provider_id=HRDPS_PROVIDER_ID,
                        product_id="hrdps-continental-2.5km",
                        spatial_footprint="st-johns",
                        field="cloud_total",
                        member_id="deterministic",
                        revision="rev-hrdps",
                        release_utc="2026-12-23T18:00:00Z",
                        valid_start_utc="2026-12-23T21:00:00Z",
                        valid_end_utc="2026-12-23T21:00:00Z",
                    ),
                    expires_utc="2026-12-30T00:00:00Z",
                    estimated_bytes=512,
                    pricing=DEFAULT_HRDPS_PRICING,
                    rights=DEFAULT_HRDPS_RIGHTS,
                    units="%",
                    evidence_kind="simulation",
                    decision_cutoff_utc="2026-12-23T21:00:00Z",
                ),
                _paid_spy,
                now_utc="2026-12-23T21:00:00Z",
            )
        self.assertEqual(ctx.exception.code, "rights_revoked")
        self.assertEqual(paid_calls, 1)

    def test_expired_source_adr0001_cutoff_and_no_stale_recommendation_survives(self) -> None:
        event_start = "2026-12-23T21:00:00Z"
        event_end = "2026-12-23T22:00:00Z"
        win = WN3EventWindow(
            run_utc="2026-12-22T18:00:00Z",
            valid_start_utc=event_start,
            valid_end_utc=event_end,
            decision_cutoff_utc="2026-12-23T21:00:00Z",
        )

        # Seed an older valid revision (expires Dec 30) AND a newer expired revision (expired Dec 23 20:00Z).
        # The newer expired revision must NOT silently fall back to the older valid revision.
        refresh_wn3_candidates(
            self.policy,
            window=win,
            sites=DEFAULT_SITES,
            fields=("total_cloud_cover",),
            revision="rev-older-still-valid",
            fetch_slice=_make_wn3_slice_fetcher(
                "2026-12-23T12:00:00Z",
                expires_utc="2026-12-30T03:22:10Z",
                revision="rev-older-still-valid",
            ),
            expires_utc="2026-12-30T03:22:10Z",
            pricing=FREE_PRICING,
            rights=SYNTH_RIGHTS,
            evidence_kind="simulation",
            now_utc="2026-12-23T12:00:00Z",
        )
        refresh_wn3_candidates(
            self.policy,
            window=win,
            sites=DEFAULT_SITES,
            fields=("total_cloud_cover",),
            revision="rev-newer-expired",
            fetch_slice=_make_wn3_slice_fetcher(
                "2026-12-23T18:00:00Z",
                expires_utc="2026-12-23T20:00:00Z",
                revision="rev-newer-expired",
            ),
            expires_utc="2026-12-23T20:00:00Z",
            pricing=FREE_PRICING,
            rights=SYNTH_RIGHTS,
            evidence_kind="simulation",
            now_utc="2026-12-23T18:00:00Z",
        )

        def _explode(*_args, **_kwargs):
            raise AssertionError("Offline mode must never invoke transport")

        offline_sched = evaluate_weather_check_schedule(
            valid_start_utc=event_start,
            valid_end_utc=event_end,
            now_utc="2026-12-23T21:15:30Z",
            decision_cutoff_utc="2026-12-23T21:15:30Z",
            event_id="expired-source-check",
            event_class="eclipse",
            site_ids=("st-johns", "whitbourne"),
            providers=("wn3", "hrdps"),
            offline=True,
            policy=self.policy,
            wn3_fetch=_explode,
            hrdps_fetch=_explode,
            evidence_kind="simulation",
        )
        self.assertEqual(offline_sched["state"], "offline")
        self.assertFalse(offline_sched["download_permitted"])
        self.assertEqual(offline_sched["totals"]["network_attempts"], 0)
        self.assertIn("wn3", offline_sched["expired_providers"])
        self.assertEqual(offline_sched["providers"]["wn3"]["freshness_status"], "expired")
        self.assertTrue(offline_sched["providers"]["wn3"]["snapshot_age"]["expired"])
        self.assertEqual(
            offline_sched["providers"]["wn3"]["snapshot_age"]["received_local"]["iso"],
            "2026-12-23T14:30:00-03:30",
        )
        self.assertEqual(offline_sched["providers"]["wn3"]["snapshot_age"]["age_human"], "3h 15m")
        self.assertEqual(offline_sched["providers"]["hrdps"]["state"], "unavailable")
        self.assertEqual(offline_sched["providers"]["hrdps"]["reason"], "missing")
        self.assertFalse(offline_sched["silent_fallback_permitted"])
        self.assertEqual(offline_sched["probability_claim_status"], PROBABILITY_CLAIM_STATUS)

        # Online mode with no replacement transport -> overall state is "stale", not "in_range".
        online_expired = evaluate_weather_check_schedule(
            valid_start_utc=event_start,
            valid_end_utc=event_end,
            now_utc="2026-12-23T21:15:30Z",
            decision_cutoff_utc="2026-12-23T21:15:30Z",
            event_id="expired-source-online",
            event_class="eclipse",
            site_ids=("st-johns", "whitbourne"),
            providers=("wn3", "hrdps"),
            offline=False,
            policy=self.policy,
            evidence_kind="simulation",
        )
        self.assertEqual(online_expired["state"], "stale")
        self.assertIn("wn3", online_expired["expired_providers"])
        self.assertFalse(online_expired["silent_fallback_permitted"])

        # Compare against pinned M5 replay metadata contract.
        replay_cmp = compare_schedule_with_pinned_replay(online_expired)
        self.assertEqual(replay_cmp["pinned_replay_issue"], 739)
        self.assertEqual(replay_cmp["probability_claim_status"], PROBABILITY_CLAIM_STATUS)
        self.assertFalse(replay_cmp["silent_fallback_permitted"])

        # ADR 0001 horizon freeze: event 2027-01-10 checked "now" = Jan 5, but cutoff = Dec 20 (21d out).
        frozen = evaluate_weather_check_schedule(
            valid_start_utc="2027-01-10T18:00:00Z",
            valid_end_utc="2027-01-10T19:00:00Z",
            now_utc="2027-01-05T18:00:00Z",
            decision_cutoff_utc="2026-12-20T18:00:00Z",
            event_id="frozen-cutoff-eclipse",
            event_class="eclipse",
            site_ids=("st-johns", "whitbourne"),
            policy=self.policy,
            wn3_fetch=_explode,
            hrdps_fetch=_explode,
            evidence_kind="simulation",
        )
        self.assertEqual(frozen["state"], "distant")
        self.assertEqual(frozen["totals"]["network_fetches"], 0)

        # ADR 0001 late receipt: received at 21:05Z excluded at 21:00Z cutoff, visible at 21:10Z.
        late_key = CacheKey(
            provider_id=WN3_PROVIDER_ID,
            product_id="res_0p1",
            spatial_footprint="wn3-cell-4956673-st-johns",
            field="temperature_2m",
            member_id="members-00-63",
            revision="rev-late",
            release_utc="2026-12-23T18:00:00Z",
            valid_start_utc="2026-12-23T21:00:00Z",
            valid_end_utc="2026-12-23T22:00:00Z",
        )
        late_res = self.policy.get_or_fetch(
            TransferRequest(
                key=late_key,
                expires_utc="2026-12-30T03:22:10Z",
                estimated_bytes=512,
                pricing=FREE_PRICING,
                rights=SYNTH_RIGHTS,
                units="K",
                evidence_kind="simulation",
                decision_cutoff_utc="2026-12-23T21:00:00Z",
            ),
            lambda: FetchResult(
                payload=b'{"temp":273.15}', received_utc="2026-12-23T21:05:00Z", units="K"
            ),
            now_utc="2026-12-23T21:05:00Z",
        )
        self.assertEqual(late_res.status, "unavailable")
        self.assertEqual(late_res.reason, "receipt_after_cutoff")
        self.assertIsNone(late_res.payload)
        cov_late = self.policy.query_coverage(
            provider_id=WN3_PROVIDER_ID,
            field="temperature_2m",
            now_utc="2026-12-23T21:10:00Z",
            decision_cutoff_utc="2026-12-23T21:10:00Z",
        )
        self.assertEqual(len(cov_late), 1)
        self.assertEqual(cov_late[0]["received_utc"], "2026-12-23T21:05:00Z")

    def test_m5_replay_comparison_deterministic_and_immutable_local(self) -> None:
        win = WN3EventWindow(
            run_utc="2026-12-22T18:00:00Z",
            valid_start_utc="2026-12-23T21:00:00Z",
            valid_end_utc="2026-12-23T22:00:00Z",
            decision_cutoff_utc="2026-12-23T21:00:00Z",
        )
        # Always run deterministic baseline comparison (CI-safe even without local m5-wn3.sqlite).
        baseline_sim = refresh_wn3_candidates(
            self.policy,
            window=win,
            sites=DEFAULT_SITES,
            fields=("total_cloud_cover",),
            revision="rev-baseline-64",
            fetch_slice=_make_wn3_slice_fetcher(
                "2026-12-23T03:36:28Z",
                expires_utc="2026-12-30T03:22:10Z",
                revision="rev-baseline-64",
                evidence_kind="simulation",
            ),
            expires_utc="2026-12-30T03:22:10Z",
            pricing=FREE_PRICING,
            rights=SYNTH_RIGHTS,
            evidence_kind="simulation",
            now_utc="2026-12-23T21:00:00Z",
        )
        candidate_63 = refresh_wn3_candidates(
            self.policy,
            window=win,
            sites=DEFAULT_SITES,
            fields=("total_cloud_cover",),
            revision="rev-candidate-63",
            fetch_slice=_make_wn3_slice_fetcher(
                "2026-12-23T20:00:00Z",
                expires_utc="2026-12-30T03:22:10Z",
                revision="rev-candidate-63",
                drop_member_at_site={("whitbourne", "total_cloud_cover"): {42}},
                evidence_kind="simulation",
            ),
            expires_utc="2026-12-30T03:22:10Z",
            pricing=FREE_PRICING,
            rights=SYNTH_RIGHTS,
            evidence_kind="simulation",
            now_utc="2026-12-23T21:00:00Z",
        )
        det_cmp = compare_with_pinned_baseline(candidate_63, baseline_sim)
        self.assertEqual(det_cmp["paired_complete_members_delta"], -1)
        self.assertEqual(det_cmp["missing_mass_delta_exact"], "1/64")
        self.assertEqual(det_cmp["probability_claim_status"], PROBABILITY_CLAIM_STATUS)

        # When local retained m5-wn3.sqlite is present, verify immutable read-only replay.
        if LOCAL_RETAINED_DB.exists():
            with closing(
                sqlite3.connect(f"{LOCAL_RETAINED_DB.as_uri()}?mode=ro&immutable=1", uri=True)
            ) as db:
                rows = db.execute("SELECT revision, metadata FROM snapshots").fetchall()
            full_rev = next(
                rev for rev, raw in rows if len(json.loads(raw)["available_leads"]) == 360
            )
            retained = read_retained_wn3_slice(
                LOCAL_RETAINED_DB,
                run_utc="2026-12-22T18:00:00Z",
                revision=full_rev,
                sites=DEFAULT_SITES,
                fields=WN3_FIELDS,
                valid_start_utc="2026-12-23T21:00:00Z",
                valid_end_utc="2026-12-23T22:00:00Z",
                decision_cutoff_utc="2026-12-23T21:00:00Z",
                now_utc="2026-12-23T21:00:00Z",
            )
            self.assertEqual(retained["evidence_kind"], "retained")
            self.assertEqual(retained["status"], "available")
            self.assertEqual(retained["member_identity"]["paired_complete_members"], 64)
            self.assertEqual(retained["member_identity"]["missing_mass"]["numerator"], 0)
            self.assertFalse(retained["ensemble_mean_substituted"])
            self.assertNotIn(str(LOCAL_RETAINED_DB), json.dumps(retained))
            for f in WN3_FIELDS:
                self.assertIn(retained["units"][f], ALLOWED_FIELD_UNITS[f])

            # Early cutoff before receipt returns unavailable (ADR 0001).
            early = read_retained_wn3_slice(
                LOCAL_RETAINED_DB,
                run_utc="2026-12-22T18:00:00Z",
                revision=full_rev,
                sites=DEFAULT_SITES,
                fields=WN3_FIELDS,
                valid_start_utc="2026-12-23T21:00:00Z",
                valid_end_utc="2026-12-23T22:00:00Z",
                decision_cutoff_utc="2026-12-23T02:00:00Z",
                now_utc="2026-12-23T21:00:00Z",
            )
            self.assertEqual(early["status"], "unavailable")
            self.assertEqual(early["reason"], "receipt_after_cutoff")

            real_cmp = compare_with_pinned_baseline(candidate_63, retained)
            self.assertEqual(real_cmp["baseline_evidence_kind"], "retained")
            self.assertEqual(real_cmp["candidate_evidence_kind"], "simulation")
            self.assertEqual(real_cmp["paired_complete_members_delta"], -1)
            self.assertEqual(real_cmp["missing_mass_delta_exact"], "1/64")
            self.assertEqual(real_cmp["probability_claim_status"], PROBABILITY_CLAIM_STATUS)

    def test_all_epic3_http_routes_and_privacy_guards(self) -> None:
        client = TestClient(create_app())

        for path in (
            "/avalon/provider-cache/policy",
            "/avalon/wn3/refresh/status",
            "/avalon/hrdps/layers",
        ):
            resp = client.get(path)
            self.assertEqual(resp.status_code, 200, path)
            self.assertEqual(resp.headers["cache-control"], "no-store")
            self.assertNotIn(str(self.db_path), resp.text)
            self.assertNotIn("m5-wn3.sqlite", resp.text)
            self.assertEqual(client.get(f"{path}?extra=1").status_code, 400)
            self.assertEqual(
                client.get(path, headers={"Origin": "https://evil.invalid"}).status_code, 403
            )

        plan = build_observing_plan(
            {
                "schema_version": "avalon-observing-plan/v1",
                "plan_id": "plan-epic3-distant-eclipse",
                "plan_kind": "upcoming",
                "replay_ref": None,
                "event": {
                    "event_id": "solar-eclipse-2027-08-02",
                    "event_class": "eclipse",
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
                    "start_utc": "2027-08-02T09:00:00Z",
                    "end_utc": "2027-08-02T12:00:00Z",
                    "display_timezone": "America/St_Johns",
                },
                "decision_cutoff": {
                    "cutoff_utc": "2026-12-23T21:00:00Z",
                    "as_of_utc": "2026-12-23T21:00:00Z",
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
        post = client.post(
            "/avalon/weather/check-schedule",
            json={"plan": plan, "now_utc": "2026-12-23T21:00:00Z"},
        )
        self.assertEqual(post.status_code, 200)
        self.assertEqual(post.headers["cache-control"], "no-store")
        body = post.json()
        self.assertEqual(body["state"], "distant")
        self.assertFalse(body["download_permitted"])
        self.assertEqual(body["totals"]["network_fetches"], 0)
        self.assertEqual(body["next_useful_check_local"]["iso"], "2027-07-18T06:30:00-02:30")
        self.assertEqual(body["probability_claim_status"], PROBABILITY_CLAIM_STATUS)

        # Cross-origin and private coordinate payloads rejected.
        self.assertEqual(
            client.post(
                "/avalon/weather/check-schedule",
                json={"plan": plan, "now_utc": "2026-12-23T21:00:00Z"},
                headers={"Origin": "https://evil.invalid"},
            ).status_code,
            403,
        )
        self.assertEqual(
            client.post(
                "/avalon/weather/check-schedule",
                json={
                    "valid_start_utc": "2027-08-02T09:00:00Z",
                    "valid_end_utc": "2027-08-02T12:00:00Z",
                    "now_utc": "2026-12-23T21:00:00Z",
                    "latitude": 47.56,
                },
            ).status_code,
            400,
        )


if __name__ == "__main__":
    unittest.main()
