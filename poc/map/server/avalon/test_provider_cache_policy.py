"""Regression tests for M6.3.1 provider coverage index and private cache policy."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import os
from pathlib import Path
import sqlite3
import stat
import tempfile
import threading
import unittest

from fastapi.testclient import TestClient

from poc.map.server.app import create_app
from .provider_cache_policy import (
    BudgetCeilings,
    CacheKey,
    DEFAULT_MAX_BYTES,
    DEFAULT_MAX_REQUESTS,
    FetchResult,
    FORBIDDEN_COORDINATE_KEYS,
    INDEXED_FIELDS,
    POLICY_SCHEMA_VERSION,
    PROBABILITY_CLAIM_STATUS,
    PolicyError,
    PricingDeclaration,
    ProviderCachePolicy,
    TransferRejectedError,
    TransferRequest,
    TransferRights,
    next_useful_check,
    policy_summary,
)


REPLAY_NOW = "2026-12-23T21:00:00Z"
REPLAY_CUTOFF = "2026-12-23T21:00:00Z"
REPLAY_RELEASE = "2026-12-23T18:00:00Z"
REPLAY_EXPIRES = "2026-12-30T03:22:10Z"
UPCOMING_EVENT_START = "2027-01-10T01:30:00Z"
UPCOMING_EVENT_END = "2027-01-10T02:00:00Z"


def _make_key(**overrides: object) -> CacheKey:
    data: dict[str, object] = {
        "provider_id": "weathernext-3",
        "product_id": "res_0p1",
        "spatial_footprint": "avalon-whitbourne",
        "field": "total_cloud_cover",
        "member_id": "member-00",
        "revision": "rev-20261223-synth",
        "release_utc": REPLAY_RELEASE,
        "valid_start_utc": "2026-12-23T22:00:00Z",
        "valid_end_utc": "2026-12-23T23:00:00Z",
    }
    data.update(overrides)
    return CacheKey(**data)  # type: ignore[arg-type]


def _make_request(key: CacheKey | None = None, **overrides: object) -> TransferRequest:
    data: dict[str, object] = {
        "key": key if key is not None else _make_key(),
        "expires_utc": REPLAY_EXPIRES,
        "estimated_bytes": 1024,
        "pricing": PricingDeclaration(
            pricing_model="free_public",
            currency="USD",
            unit_rate_usd=0,
            unit="request",
            estimated_cost_usd=0,
            pricing_evidence="Open public fixture declaration",
        ),
        "rights": TransferRights(
            licence="Open-Government-Licence-Canada",
            store_allowed=True,
            share_allowed=False,
            attribution="Synthetic test fixture",
        ),
        "units": "%",
        "evidence_kind": "simulation",
        "metadata": {"grid": "res_0p1", "site_label": "whitbourne"},
        "decision_cutoff_utc": REPLAY_CUTOFF,
    }
    data.update(overrides)
    return TransferRequest(**data)  # type: ignore[arg-type]


class ProviderCachePolicyTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.private_dir = Path(self._tmp.name) / "private-state"
        self.db_path = self.private_dir / "provider-cache.sqlite"
        self.policy = ProviderCachePolicy(
            self.db_path,
            ceilings=BudgetCeilings(max_requests=8, max_bytes=65536, max_cost_usd=0),
            now_fn=lambda: REPLAY_NOW,
        )

    def test_single_flight_concurrent_reads_share_one_fetch(self) -> None:
        callers = 8
        barrier = threading.Barrier(callers)
        fetch_started = threading.Event()
        release_fetch = threading.Event()
        counter_lock = threading.Lock()
        calls = 0

        def slow_fetch() -> FetchResult:
            nonlocal calls
            with counter_lock:
                calls += 1
            fetch_started.set()
            release_fetch.wait(timeout=5.0)
            return FetchResult(
                payload=b'{"cloud":82.775}',
                received_utc="2026-12-23T20:55:00Z",
                units="%",
                metadata={"note": "synthetic-whitbourne"},
            )

        req = _make_request()

        def worker(_idx: int):
            barrier.wait(timeout=5.0)
            return self.policy.get_or_fetch(req, slow_fetch, now_utc=REPLAY_NOW)

        with ThreadPoolExecutor(max_workers=callers) as pool:
            futures = [pool.submit(worker, i) for i in range(callers)]
            self.assertTrue(fetch_started.wait(timeout=5.0))
            # Give follower threads a moment to park on the single-flight event.
            threading.Event().wait(0.05)
            release_fetch.set()
            results = [f.result(timeout=5.0) for f in futures]

        self.assertEqual(calls, 1)
        leaders = [r for r in results if r.network_fetches == 1]
        followers = [r for r in results if r.network_fetches == 0]
        self.assertEqual(len(leaders), 1)
        self.assertEqual(len(followers), callers - 1)
        self.assertEqual(leaders[0].status, "fetched")
        self.assertFalse(leaders[0].from_cache)
        self.assertTrue(any(f.shared_inflight for f in followers))
        for f in followers:
            self.assertEqual(f.status, "hit")
            self.assertTrue(f.from_cache)
            self.assertEqual(f.payload, b'{"cloud":82.775}')

        # Repeat read hits private SQLite DB with zero fetches.
        repeat = self.policy.get_or_fetch(
            req,
            lambda: (_ for _ in ()).throw(AssertionError("fetch must not be called on cache hit")),
            now_utc=REPLAY_NOW,
        )
        self.assertEqual(calls, 1)
        self.assertEqual(repeat.status, "hit")
        self.assertTrue(repeat.from_cache)
        self.assertFalse(repeat.shared_inflight)
        self.assertEqual(repeat.network_fetches, 0)
        self.assertEqual(repeat.payload, b'{"cloud":82.775}')

        summary = self.policy.ledger_summary()
        self.assertEqual(summary["used"]["requests"], 1)
        self.assertEqual(summary["used"]["bytes"], len(b'{"cloud":82.775}'))
        self.assertEqual(summary["used"]["cost_microusd"], 0)
        self.assertEqual(summary["indexed_count"], 1)

    def test_pre_network_rejections_zero_fetches(self) -> None:
        calls = 0

        def counting_fetch() -> FetchResult:
            nonlocal calls
            calls += 1
            return FetchResult(payload=b"ok", received_utc="2026-12-23T20:50:00Z", units="%")

        # 1. Expired request
        expired_req = _make_request(expires_utc="2026-12-23T21:00:00Z")
        with self.assertRaises(TransferRejectedError) as ctx:
            self.policy.get_or_fetch(expired_req, counting_fetch, now_utc=REPLAY_NOW)
        self.assertEqual(ctx.exception.code, "expired_request")

        # 2. Cutoff-incompatible request (release after decision cutoff)
        future_release_key = _make_key(release_utc="2026-12-23T21:01:00Z")
        with self.assertRaises(TransferRejectedError) as ctx:
            self.policy.get_or_fetch(_make_request(future_release_key), counting_fetch, now_utc=REPLAY_NOW)
        self.assertEqual(ctx.exception.code, "cutoff_incompatible")

        # 3. Unpriced / unknown-cost transfer
        unpriced_req = _make_request(
            pricing=PricingDeclaration(pricing_model="unpriced", estimated_cost_usd=0)
        )
        with self.assertRaises(TransferRejectedError) as ctx:
            self.policy.get_or_fetch(unpriced_req, counting_fetch, now_utc=REPLAY_NOW)
        self.assertEqual(ctx.exception.code, "unpriced_transfer")

        unknown_model_req = _make_request(
            pricing=PricingDeclaration(pricing_model="pay_later", estimated_cost_usd=0)
        )
        with self.assertRaises(TransferRejectedError) as ctx:
            self.policy.get_or_fetch(unknown_model_req, counting_fetch, now_utc=REPLAY_NOW)
        self.assertEqual(ctx.exception.code, "unpriced_transfer")

        # 4. Contradictory free_public with non-zero cost, or non-USD currency
        bad_free_req = _make_request(
            pricing=PricingDeclaration(pricing_model="free_public", unit_rate_usd="0.01", estimated_cost_usd="0.01")
        )
        with self.assertRaises(TransferRejectedError) as ctx:
            self.policy.get_or_fetch(bad_free_req, counting_fetch, now_utc=REPLAY_NOW)
        self.assertEqual(ctx.exception.code, "invalid_pricing")

        cad_req = _make_request(
            pricing=PricingDeclaration(pricing_model="priced", currency="CAD", unit_rate_usd="0.01", estimated_cost_usd="0.01")
        )
        with self.assertRaises(TransferRejectedError) as ctx:
            self.policy.get_or_fetch(cad_req, counting_fetch, now_utc=REPLAY_NOW)
        self.assertEqual(ctx.exception.code, "invalid_pricing")

        # 5. Over cost limit on default $0 cap
        priced_req = _make_request(
            pricing=PricingDeclaration(pricing_model="priced", unit_rate_usd="0.05", estimated_cost_usd="0.05")
        )
        with self.assertRaises(TransferRejectedError) as ctx:
            self.policy.get_or_fetch(priced_req, counting_fetch, now_utc=REPLAY_NOW)
        self.assertEqual(ctx.exception.code, "cost_limit_exceeded")

        # 6. Over byte limit
        huge_req = _make_request(estimated_bytes=65537)
        with self.assertRaises(TransferRejectedError) as ctx:
            self.policy.get_or_fetch(huge_req, counting_fetch, now_utc=REPLAY_NOW)
        self.assertEqual(ctx.exception.code, "byte_limit_exceeded")

        # 7. Storage rights revoked / disallowed
        revoked_rights = _make_request(rights=TransferRights(licence="test", revoked=True))
        with self.assertRaises(TransferRejectedError) as ctx:
            self.policy.get_or_fetch(revoked_rights, counting_fetch, now_utc=REPLAY_NOW)
        self.assertEqual(ctx.exception.code, "rights_revoked")

        no_store = _make_request(rights=TransferRights(licence="test", store_allowed=False))
        with self.assertRaises(TransferRejectedError) as ctx:
            self.policy.get_or_fetch(no_store, counting_fetch, now_utc=REPLAY_NOW)
        self.assertEqual(ctx.exception.code, "invalid_rights")

        self.assertEqual(calls, 0)
        summary = self.policy.ledger_summary()
        self.assertEqual(summary["used"]["requests"], 0)
        self.assertEqual(summary["used"]["bytes"], 0)
        self.assertEqual(summary["used"]["cost_microusd"], 0)
        self.assertEqual(summary["rejections_count"], 10)
        codes = {row["code"] for row in self.policy.rejection_audit()}
        self.assertTrue(
            {
                "expired_request",
                "cutoff_incompatible",
                "unpriced_transfer",
                "invalid_pricing",
                "cost_limit_exceeded",
                "byte_limit_exceeded",
                "rights_revoked",
                "invalid_rights",
            }.issubset(codes)
        )

    def test_request_and_configured_twenty_dollar_cost_ceilings(self) -> None:
        db2 = self.private_dir / "cap20.sqlite"
        policy = ProviderCachePolicy(
            db2,
            ceilings=BudgetCeilings(max_requests=2, max_bytes=1000, max_cost_usd=Decimal("20")),
            now_fn=lambda: REPLAY_NOW,
        )
        calls = 0

        def priced_fetch() -> FetchResult:
            nonlocal calls
            calls += 1
            return FetchResult(payload=b"data", received_utc="2026-12-23T20:50:00Z", units="%")

        req1 = _make_request(
            _make_key(member_id="member-00"),
            estimated_bytes=100,
            pricing=PricingDeclaration(pricing_model="priced", unit_rate_usd="15.00", estimated_cost_usd="15.00"),
        )
        res1 = policy.get_or_fetch(req1, priced_fetch, now_utc=REPLAY_NOW)
        self.assertEqual(res1.status, "fetched")
        self.assertEqual(calls, 1)

        # Exceeds remaining $5 of $20 cap -> rejected pre-network
        req_over_cost = _make_request(
            _make_key(member_id="member-01"),
            estimated_bytes=100,
            pricing=PricingDeclaration(pricing_model="priced", unit_rate_usd="6.00", estimated_cost_usd="6.00"),
        )
        with self.assertRaises(TransferRejectedError) as ctx:
            policy.get_or_fetch(req_over_cost, priced_fetch, now_utc=REPLAY_NOW)
        self.assertEqual(ctx.exception.code, "cost_limit_exceeded")
        self.assertEqual(calls, 1)

        # Second request fits both request cap (2/2) and cost cap ($19.50 / $20.00)
        req2 = _make_request(
            _make_key(member_id="member-02"),
            estimated_bytes=100,
            pricing=PricingDeclaration(pricing_model="priced", unit_rate_usd="4.50", estimated_cost_usd="4.50"),
        )
        res2 = policy.get_or_fetch(req2, priced_fetch, now_utc=REPLAY_NOW)
        self.assertEqual(res2.status, "fetched")
        self.assertEqual(calls, 2)

        # Third request hits request ceiling -> rejected pre-network
        req3 = _make_request(_make_key(member_id="member-03"), estimated_bytes=10)
        with self.assertRaises(TransferRejectedError) as ctx:
            policy.get_or_fetch(req3, priced_fetch, now_utc=REPLAY_NOW)
        self.assertEqual(ctx.exception.code, "request_limit_exceeded")
        self.assertEqual(calls, 2)

        summary = policy.ledger_summary()
        self.assertEqual(summary["used"]["requests"], 2)
        self.assertEqual(summary["used"]["cost_usd"], "19.5")
        self.assertEqual(summary["remaining"]["cost_usd"], "0.5")
        self.assertEqual(summary["remaining"]["requests"], 0)

    def test_adr0001_cutoff_excludes_late_receipt_and_preserves_for_later_cutoff(self) -> None:
        key_late = _make_key(spatial_footprint="avalon-stjohns", revision="rev-late")
        req_late = _make_request(key_late, decision_cutoff_utc=REPLAY_CUTOFF)

        # Callback completes at 21:05Z — AFTER the 21:00Z decision cutoff!
        res = self.policy.get_or_fetch(
            req_late,
            lambda: FetchResult(
                payload=b'{"cloud":98.975}',
                received_utc="2026-12-23T21:05:00Z",
                units="%",
            ),
            now_utc=REPLAY_NOW,
        )
        self.assertEqual(res.status, "unavailable")
        self.assertEqual(res.reason, "receipt_after_cutoff")
        self.assertIsNone(res.payload)
        self.assertFalse(res.silent_fallback_permitted)
        self.assertEqual(res.probability_claim_status, PROBABILITY_CLAIM_STATUS)

        # Lookup at 21:00Z cutoff MUST exclude the late receipt.
        early = self.policy.get(key_late, now_utc="2026-12-23T21:10:00Z", decision_cutoff_utc=REPLAY_CUTOFF)
        self.assertEqual(early.status, "unavailable")
        self.assertEqual(early.reason, "receipt_after_cutoff")
        self.assertIsNone(early.payload)

        # Query coverage at 21:00Z excludes by default, annotates when include_unavailable=True.
        self.assertEqual(
            self.policy.query_coverage(now_utc="2026-12-23T21:10:00Z", decision_cutoff_utc=REPLAY_CUTOFF),
            [],
        )
        annotated = self.policy.query_coverage(
            now_utc="2026-12-23T21:10:00Z",
            decision_cutoff_utc=REPLAY_CUTOFF,
            include_unavailable=True,
        )
        self.assertEqual(len(annotated), 1)
        self.assertEqual(annotated[0]["availability_status"], "unavailable")
        self.assertEqual(annotated[0]["reason"], "receipt_after_cutoff")

        # Lookup at a LATER cutoff (21:10Z) sees the real stored receipt with America/St_Johns display.
        later = self.policy.get(key_late, now_utc="2026-12-23T21:10:00Z", decision_cutoff_utc="2026-12-23T21:10:00Z")
        self.assertEqual(later.status, "hit")
        self.assertEqual(later.payload, b'{"cloud":98.975}')
        assert later.record is not None
        self.assertEqual(later.record["received_utc"], "2026-12-23T21:05:00Z")
        self.assertEqual(later.record["received_local"]["iso"], "2026-12-23T17:35:00-03:30")
        self.assertEqual(later.record["display_timezone"], "America/St_Johns")

    def test_missing_stale_expired_corrupt_no_silent_fallback(self) -> None:
        missing_key = _make_key(spatial_footprint="avalon-stjohns", revision="rev-missing")
        missing = self.policy.get(missing_key, now_utc=REPLAY_NOW, decision_cutoff_utc=REPLAY_CUTOFF)
        self.assertEqual(missing.status, "unavailable")
        self.assertEqual(missing.reason, "missing")
        self.assertIsNone(missing.payload)
        self.assertFalse(missing.silent_fallback_permitted)

        # Store short-lived entry and verify expiry transition.
        short_key = _make_key(revision="rev-short")
        short_req = _make_request(short_key, expires_utc="2026-12-23T21:30:00Z")
        self.policy.get_or_fetch(
            short_req,
            lambda: FetchResult(payload=b"short", received_utc="2026-12-23T20:50:00Z", units="%"),
            now_utc=REPLAY_NOW,
        )
        expired = self.policy.get(short_key, now_utc="2026-12-23T21:30:00Z")
        self.assertEqual(expired.status, "unavailable")
        self.assertEqual(expired.freshness_status, "expired")
        self.assertEqual(expired.reason, "snapshot_expired")
        self.assertIsNone(expired.payload)

        # Tamper payload directly in SQLite -> integrity_failed, no fallback.
        with sqlite3.connect(str(self.db_path)) as db:
            db.execute("UPDATE coverage_index SET payload = ? WHERE key_id = ?", (b"XCORR", short_key.key_id()))
            db.commit()
        corrupt = self.policy.get(short_key, now_utc="2026-12-23T21:10:00Z")
        self.assertEqual(corrupt.status, "unavailable")
        self.assertEqual(corrupt.reason, "integrity_failed")
        self.assertIsNone(corrupt.payload)

        # purge_expired removes expired rows while preserving ledger totals.
        purged = self.policy.purge_expired(now_utc="2026-12-23T21:31:00Z")
        self.assertEqual(purged, 1)
        summary = self.policy.ledger_summary()
        self.assertEqual(summary["indexed_count"], 0)
        self.assertEqual(summary["used"]["requests"], 1)
        self.assertEqual(summary["used"]["bytes"], 5)

    def test_private_coordinates_rejected_in_keys_and_metadata(self) -> None:
        calls = 0

        def never_called() -> FetchResult:
            nonlocal calls
            calls += 1
            return FetchResult(payload=b"no")

        for bad_fp in ("47.5615,-52.7126", "47.56, -52.71", "lat=47.56", "lon=-52.71"):
            with self.subTest(footprint=bad_fp):
                with self.assertRaises(PolicyError) as ctx:
                    _make_key(spatial_footprint=bad_fp).normalized()
                self.assertEqual(ctx.exception.code, "private_coordinates_forbidden")

        for coord_key in sorted(FORBIDDEN_COORDINATE_KEYS):
            with self.subTest(metadata_key=coord_key):
                req = _make_request(metadata={"nested": [{coord_key: 47.56}]})
                with self.assertRaises(TransferRejectedError) as ctx:
                    self.policy.get_or_fetch(req, never_called, now_utc=REPLAY_NOW)
                self.assertEqual(ctx.exception.code, "private_coordinates_forbidden")

        self.assertEqual(calls, 0)

        # Fetched metadata with private coordinates is also rejected and reservation settled.
        with self.assertRaises(PolicyError) as ctx:
            self.policy.get_or_fetch(
                _make_request(_make_key(revision="rev-bad-meta")),
                lambda: FetchResult(payload=b"ok", received_utc="2026-12-23T20:50:00Z", metadata={"gps": "secret"}),
                now_utc=REPLAY_NOW,
            )
        self.assertEqual(ctx.exception.code, "private_coordinates_forbidden")
        with sqlite3.connect(str(self.db_path)) as db:
            states = [r[0] for r in db.execute("SELECT state FROM transfer_ledger").fetchall()]
        self.assertEqual(states, ["failed"])

    def test_overrun_stops_ledger_and_revocation_discards_inflight(self) -> None:
        # Actual bytes exceeding reserved bytes stops ledger.
        req_small = _make_request(_make_key(revision="rev-overrun"), estimated_bytes=4)
        with self.assertRaises(TransferRejectedError) as ctx:
            self.policy.get_or_fetch(
                req_small,
                lambda: FetchResult(payload=b"123456", received_utc="2026-12-23T20:50:00Z", units="%"),
                now_utc=REPLAY_NOW,
            )
        self.assertEqual(ctx.exception.code, "byte_limit_exceeded")
        self.assertTrue(self.policy.ledger_summary()["stopped"])

        calls = 0

        def blocked() -> FetchResult:
            nonlocal calls
            calls += 1
            return FetchResult(payload=b"x")

        with self.assertRaises(TransferRejectedError) as ctx:
            self.policy.get_or_fetch(_make_request(_make_key(revision="rev-after-stop")), blocked, now_utc=REPLAY_NOW)
        self.assertEqual(ctx.exception.code, "ledger_stopped")
        self.assertEqual(calls, 0)

        # Separate DB: mid-flight revocation discards fetched payload.
        rev_policy = ProviderCachePolicy(
            self.private_dir / "revoke.sqlite",
            ceilings=BudgetCeilings(max_requests=4, max_bytes=4096, max_cost_usd=0),
            now_fn=lambda: REPLAY_NOW,
        )

        def fetch_then_revoke() -> FetchResult:
            rev_policy.revoke_provider("weathernext-3", "licence withdrawn", now_utc=REPLAY_NOW)
            return FetchResult(payload=b"discard", received_utc="2026-12-23T20:50:00Z", units="%")

        with self.assertRaises(TransferRejectedError) as ctx:
            rev_policy.get_or_fetch(_make_request(), fetch_then_revoke, now_utc=REPLAY_NOW)
        self.assertEqual(ctx.exception.code, "rights_revoked")
        self.assertEqual(rev_policy.ledger_summary()["indexed_count"], 0)
        self.assertEqual(rev_policy.ledger_summary()["revoked_providers"], ["weathernext-3"])

    def test_persistence_across_restarts_members_and_permissions(self) -> None:
        db3 = self.private_dir / "persist.sqlite"
        p1 = ProviderCachePolicy(
            db3,
            ceilings=BudgetCeilings(max_requests=10, max_bytes=10000, max_cost_usd=20),
            now_fn=lambda: REPLAY_NOW,
        )
        # Store two distinct ensemble members and one deterministic HRDPS entry for positive upcoming event date.
        for provider, product, member, ev_kind, cost in (
            ("weathernext-3", "res_0p1", "member-00", "provider", "0.25"),
            ("weathernext-3", "res_0p1", "member-01", "provider", "0.25"),
            ("hrdps", "continental-2.5km", "deterministic", "simulation", "0"),
        ):
            key = _make_key(
                provider_id=provider,
                product_id=product,
                member_id=member,
                valid_start_utc=UPCOMING_EVENT_START,
                valid_end_utc=UPCOMING_EVENT_END,
            )
            pricing = (
                PricingDeclaration(pricing_model="priced", unit_rate_usd=cost, estimated_cost_usd=cost)
                if Decimal(cost) > 0
                else PricingDeclaration(pricing_model="free_public")
            )
            req = _make_request(
                key,
                expires_utc="2027-01-11T00:00:00Z",
                estimated_bytes=64,
                pricing=pricing,
                evidence_kind=ev_kind,
                decision_cutoff_utc=None,
            )
            res = p1.get_or_fetch(
                req,
                lambda m=member: FetchResult(
                    payload=f"member:{m}".encode(),
                    received_utc="2026-12-23T20:59:00Z",
                    units="%",
                ),
                now_utc=REPLAY_NOW,
            )
            self.assertEqual(res.status, "fetched")

        # Verify POSIX private permissions and WAL mode.
        self.assertEqual(stat.S_IMODE(os.stat(db3).st_mode), 0o600)
        with sqlite3.connect(str(db3)) as db:
            mode = db.execute("PRAGMA journal_mode").fetchone()[0]
        self.assertEqual(mode.lower(), "wal")

        # Re-open from scratch simulating process restart.
        p2 = ProviderCachePolicy(
            db3,
            ceilings=BudgetCeilings(max_requests=10, max_bytes=10000, max_cost_usd=20),
            now_fn=lambda: REPLAY_NOW,
        )
        summary = p2.ledger_summary()
        self.assertEqual(summary["used"]["requests"], 3)
        self.assertEqual(summary["used"]["cost_usd"], "0.5")
        self.assertEqual(summary["remaining"]["cost_usd"], "19.5")
        self.assertEqual(summary["indexed_count"], 3)
        self.assertNotIn(str(db3), str(summary))

        # Member identity preserved on cache hit with 0 network fetches.
        hit = p2.get(
            _make_key(
                member_id="member-01",
                valid_start_utc=UPCOMING_EVENT_START,
                valid_end_utc=UPCOMING_EVENT_END,
            ),
            now_utc=REPLAY_NOW,
        )
        self.assertEqual(hit.status, "hit")
        self.assertEqual(hit.network_fetches, 0)
        self.assertEqual(hit.payload, b"member:member-01")
        assert hit.record is not None
        self.assertEqual(hit.record["member_id"], "member-01")
        self.assertEqual(hit.record["evidence_kind"], "provider")
        self.assertEqual(hit.record["valid_start_local"]["iso"], "2027-01-09T22:00:00-03:30")

    def test_next_useful_check_distant_and_near_events(self) -> None:
        distant = next_useful_check("2027-02-01T00:00:00Z", now_utc=REPLAY_NOW, horizon_hours=360)
        self.assertEqual(distant["status"], "beyond_horizon")
        self.assertEqual(distant["reason"], "event_beyond_provider_horizon")
        self.assertEqual(distant["next_check_utc"], "2027-01-17T00:00:00Z")
        self.assertEqual(distant["next_check_local"]["iso"], "2027-01-16T20:30:00-03:30")
        self.assertFalse(distant["silent_fallback_permitted"])

        # 2027-01-10T01:30:00Z is 412.5 h after 2026-12-23T21:00:00Z (> 360 h horizon).
        jan_jupiter = next_useful_check(UPCOMING_EVENT_START, now_utc=REPLAY_NOW, horizon_hours=360)
        self.assertEqual(jan_jupiter["status"], "beyond_horizon")
        self.assertEqual(jan_jupiter["next_check_utc"], "2026-12-26T01:30:00Z")
        self.assertEqual(jan_jupiter["next_check_local"]["iso"], "2026-12-25T22:00:00-03:30")

        near = next_useful_check("2026-12-25T00:00:00Z", now_utc=REPLAY_NOW, horizon_hours=360, cadence_hours=6)
        self.assertEqual(near["status"], "within_horizon")
        self.assertEqual(near["next_check_utc"], "2026-12-24T00:00:00Z")
        self.assertEqual(near["next_check_local"]["iso"], "2026-12-23T20:30:00-03:30")

        started = next_useful_check("2026-12-23T20:00:00Z", now_utc=REPLAY_NOW)
        self.assertEqual(started["status"], "window_started")
        self.assertIsNone(started["next_check_utc"])

    def test_policy_summary_and_readonly_http_route(self) -> None:
        summary = policy_summary()
        self.assertEqual(summary["schema_version"], POLICY_SCHEMA_VERSION)
        self.assertEqual(summary["default_ceilings"]["max_requests"], DEFAULT_MAX_REQUESTS)
        self.assertEqual(summary["default_ceilings"]["max_bytes"], DEFAULT_MAX_BYTES)
        self.assertEqual(summary["default_ceilings"]["max_cost_usd"], "0")
        self.assertEqual(summary["indexed_fields"], list(INDEXED_FIELDS))
        self.assertFalse(summary["silent_fallback_permitted"])
        self.assertEqual(summary["probability_claim_status"], PROBABILITY_CLAIM_STATUS)

        client = TestClient(create_app())
        resp = client.get("/avalon/provider-cache/policy")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers["cache-control"], "no-store")
        body = resp.json()
        self.assertEqual(body["schema_version"], POLICY_SCHEMA_VERSION)
        self.assertEqual(body["rejected_pricing_models"], ["unpriced"])
        self.assertFalse(body["silent_fallback_permitted"])
        self.assertNotIn(str(self.db_path), resp.text)

        # Query parameters and cross-origin requests rejected.
        self.assertEqual(client.get("/avalon/provider-cache/policy?foo=1").status_code, 400)
        self.assertEqual(
            client.get("/avalon/provider-cache/policy", headers={"Origin": "https://evil.invalid"}).status_code,
            403,
        )

    def test_distinct_members_do_not_collide_and_fetch_error_cleans_up(self) -> None:
        seen: list[str] = []
        for mid in ("member-00", "member-01"):
            req = _make_request(_make_key(member_id=mid))
            res = self.policy.get_or_fetch(
                req,
                lambda m=mid: (seen.append(m), FetchResult(payload=m.encode(), received_utc="2026-12-23T20:50:00Z", units="%"))[1],
                now_utc=REPLAY_NOW,
            )
            self.assertEqual(res.status, "fetched")
            self.assertEqual(res.payload, mid.encode())
        self.assertEqual(seen, ["member-00", "member-01"])

        # Transient fetch error settles reservation as failed (charged conservatively) and cleans _inflight.
        err_key = _make_key(member_id="member-02")
        err_req = _make_request(err_key, estimated_bytes=200)
        with self.assertRaisesRegex(RuntimeError, "upstream timeout"):
            self.policy.get_or_fetch(
                err_req,
                lambda: (_ for _ in ()).throw(RuntimeError("upstream timeout")),
                now_utc=REPLAY_NOW,
            )
        self.assertEqual(self.policy._inflight, {})
        summary = self.policy.ledger_summary()
        self.assertEqual(summary["used"]["requests"], 3)
        self.assertEqual(summary["used"]["bytes"], len(b"member-00") + len(b"member-01") + 200)
        self.assertEqual(summary["indexed_count"], 2)
        self.assertEqual(self.policy.get(err_key, now_utc=REPLAY_NOW).reason, "missing")


if __name__ == "__main__":
    unittest.main()
