"""Regression tests for M6.3.2 bounded WeatherNext 3 candidate-site refresh (#834)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from decimal import Decimal
import json
import os
from pathlib import Path
import sqlite3
import struct
import tempfile
import threading
import unittest

from fastapi.testclient import TestClient

from poc.map.server.app import create_app
from .provider_cache_policy import (
    BudgetCeilings,
    FetchResult,
    PROBABILITY_CLAIM_STATUS,
    PricingDeclaration,
    ProviderCachePolicy,
    TransferRights,
)
from .wn3_refresh import (
    ALLOWED_FIELD_UNITS,
    CANONICAL_FIELD_UNITS,
    CandidateSite,
    FIELDS,
    M6_MAX_COST_USD,
    MEMBERS,
    MEMBER_COUNT,
    MEMBER_LABELS,
    PUBLIC_TOWN_CELLS,
    RETAINED_ALIASES,
    RETAINED_ATTRIBUTION,
    RETAINED_RIGHTS,
    RETAINED_SCHEMA_USER_VERSION,
    RETAINED_SOURCE,
    SLICE_PAYLOAD_SCHEMA_VERSION,
    WN3EventWindow,
    WN3RefreshError,
    WN3_REFRESH_SCHEMA_VERSION,
    bounded_wn3_ceilings,
    compare_with_pinned_baseline,
    decode_and_validate_slice_payload,
    encode_slice_payload,
    read_retained_wn3_slice,
    refresh_wn3_candidates,
    slice_cache_key,
    wn3_refresh_summary,
)


REPLAY_RUN = "2026-12-22T18:00:00Z"
REPLAY_START = "2026-12-23T21:00:00Z"
REPLAY_END = "2026-12-23T22:00:00Z"
REPLAY_CUTOFF = "2026-12-23T21:00:00Z"
REPLAY_NOW = "2026-12-23T21:00:00Z"
REPLAY_RECEIVED = "2026-12-23T20:30:00Z"
REPLAY_RELEASE = "2026-12-23T19:00:00Z"
REPLAY_EXPIRES = "2026-12-30T03:22:10Z"
SYNTH_REV = "rev-20261223-wn3-synth"
SYNTH_SHA_REV = "a" * 64

ST_JOHNS = CandidateSite("st-johns", PUBLIC_TOWN_CELLS["st-johns"])
WHITBOURNE = CandidateSite("whitbourne", PUBLIC_TOWN_CELLS["whitbourne"])
DEFAULT_SITES = (ST_JOHNS, WHITBOURNE)

FREE_PRICING = PricingDeclaration(
    pricing_model="free_public",
    currency="USD",
    unit_rate_usd=0,
    unit="request",
    estimated_cost_usd=0,
    pricing_evidence="Synthetic offline fixture",
)
SYNTH_RIGHTS = TransferRights(
    licence="synthetic-local-test-fixture",
    store_allowed=True,
    share_allowed=False,
    attribution="Synthetic test fixture",
)

LOCAL_RETAINED_DB = Path.home() / ".local/state/advancedWeather/m5-wn3.sqlite"


def _synth_value(field: str, member: int, hour_idx: int, site_idx: int) -> float:
    """Deterministic in-domain synthetic WeatherNext 3 values."""
    if field.endswith("cloud_cover"):
        return round(0.1 + 0.01 * (member % 64) + 0.02 * hour_idx + 0.03 * site_idx, 4)
    if "temperature" in field:
        base = 270.0 if field == "temperature_2m" else 266.0
        return round(base + 0.05 * member + 0.2 * hour_idx + 0.3 * site_idx, 4)
    # Wind components (m s**-1)
    sign = 1.0 if field.startswith("u_") else -1.0
    return round(sign * (2.0 + 0.1 * member + 0.3 * hour_idx + 0.2 * site_idx), 4)


def _synth_member_map(
    field: str,
    window: WN3EventWindow,
    site_idx: int,
    *,
    drop: set[tuple[int, int]] | None = None,
) -> dict[int, list[float | None]]:
    drop = drop or set()
    n_hours = len(window.valid_times_utc)
    return {
        m: [
            None if (m, h) in drop else _synth_value(field, m, h, site_idx)
            for h in range(n_hours)
        ]
        for m in MEMBERS
    }


def _make_window(**overrides: str) -> WN3EventWindow:
    data = {
        "run_utc": REPLAY_RUN,
        "valid_start_utc": REPLAY_START,
        "valid_end_utc": REPLAY_END,
        "decision_cutoff_utc": REPLAY_CUTOFF,
    }
    data.update(overrides)
    return WN3EventWindow(**data)


def _make_retained_fixture_db(
    path: Path,
    *,
    rights: str = RETAINED_RIGHTS,
    expires: str = REPLAY_EXPIRES,
    readiness: str = "2026-12-23T01:30:00Z",
    band_receipt: str = "2026-12-23T03:30:00Z",
    nan_slots: list[tuple[int, str, int, int]] | None = None,
    units_override: dict[str, str] | None = None,
    corrupt_payload_for: tuple[int, str] | None = None,
    leads: tuple[int, ...] = (27, 28),
) -> str:
    """Create a synthetic owner-only retained WN3 v1 SQLite database for offline tests."""
    nan_set = set(nan_slots or [])
    units = dict(CANONICAL_FIELD_UNITS)
    if units_override:
        units.update(units_override)
    meta = {
        "run": REPLAY_RUN,
        "cells": [
            {"id": ST_JOHNS.cell_id, "alias": "st-johns"},
            {"id": WHITBOURNE.cell_id, "alias": "whitbourne"},
        ],
        "units": units,
        "available_leads": list(leads),
        "readiness": readiness,
        "release": None,
        "receipt": band_receipt,
        "expires": expires,
        "source": RETAINED_SOURCE,
        "attribution": RETAINED_ATTRIBUTION,
        "rights": rights,
    }
    band_id = "b" * 64
    with closing(sqlite3.connect(str(path))) as db:
        db.executescript(
            f"""
            CREATE TABLE snapshots (run TEXT, revision TEXT PRIMARY KEY, metadata TEXT);
            CREATE TABLE snapshot_bands (revision TEXT, band TEXT, PRIMARY KEY (revision, band));
            CREATE TABLE bands (id TEXT PRIMARY KEY, receipt TEXT, parents TEXT);
            CREATE TABLE samples (band TEXT, lead INTEGER, field TEXT, payload BLOB,
                                  PRIMARY KEY (band, lead, field)) WITHOUT ROWID;
            PRAGMA user_version={RETAINED_SCHEMA_USER_VERSION};
            """
        )
        with db:
            db.execute("INSERT INTO snapshots VALUES (?, ?, ?)", (REPLAY_RUN, SYNTH_SHA_REV, json.dumps(meta)))
            db.execute("INSERT INTO bands VALUES (?, ?, ?)", (band_id, band_receipt, "{}"))
            db.execute("INSERT INTO snapshot_bands VALUES (?, ?)", (SYNTH_SHA_REV, band_id))
            for h_idx, lead in enumerate(leads):
                for field in ("total_cloud_cover", "temperature_2m"):
                    if corrupt_payload_for == (lead, field):
                        payload = b"short-corrupt"
                    else:
                        vals: list[float] = []
                        for m in MEMBERS:
                            for s_idx in range(len(RETAINED_ALIASES)):
                                if (lead, field, m, s_idx) in nan_set:
                                    vals.append(float("nan"))
                                else:
                                    vals.append(_synth_value(field, m, h_idx, s_idx))
                        payload = struct.pack(f"<{len(vals)}f", *vals)
                    db.execute("INSERT INTO samples VALUES (?, ?, ?, ?)", (band_id, lead, field, payload))
    os.chmod(path, 0o600)
    return SYNTH_SHA_REV


class WN3RefreshTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp_path = Path(self._tmp.name).resolve()
        self.cache_db = self.tmp_path / "private-cache" / "provider-cache.sqlite"
        self.policy = ProviderCachePolicy(
            self.cache_db,
            ceilings=bounded_wn3_ceilings(max_requests=32, max_bytes=1024 * 1024, max_cost_usd=0),
            now_fn=lambda: REPLAY_NOW,
        )

    def _fetcher(
        self,
        *,
        drops: dict[tuple[str, str], set[tuple[int, int]]] | None = None,
        received_utc: str = REPLAY_RECEIVED,
        release_utc: str | None = REPLAY_RELEASE,
        expires_utc: str = REPLAY_EXPIRES,
        evidence_kind: str = "simulation",
        calls: list[tuple[str, str]] | None = None,
        revision: str = SYNTH_REV,
    ):
        drops = drops or {}

        def fetch(site: CandidateSite, field: str, window: WN3EventWindow) -> FetchResult:
            if calls is not None:
                calls.append((site.site_id, field))
            s_idx = 0 if site.site_id == "st-johns" else 1
            payload = encode_slice_payload(
                site=site,
                field=field,
                units=CANONICAL_FIELD_UNITS[field],
                run_utc=window.run_utc,
                revision=revision,
                valid_times_utc=window.valid_times_utc,
                member_values=_synth_member_map(field, window, s_idx, drop=drops.get((site.site_id, field))),
                evidence_kind=evidence_kind,
                release_utc=release_utc,
            )
            return FetchResult(
                payload=payload,
                received_utc=received_utc,
                release_utc=release_utc,
                expires_utc=expires_utc,
                units=CANONICAL_FIELD_UNITS[field],
            )

        return fetch

    def test_full_64_member_slice_replay_and_cache_reuse(self) -> None:
        window = _make_window()
        calls: list[tuple[str, str]] = []
        fields = ("total_cloud_cover", "temperature_2m")

        first = refresh_wn3_candidates(
            self.policy,
            window=window,
            sites=DEFAULT_SITES,
            fields=fields,
            revision=SYNTH_REV,
            fetch_slice=self._fetcher(calls=calls),
            expires_utc=REPLAY_EXPIRES,
            pricing=FREE_PRICING,
            rights=SYNTH_RIGHTS,
            evidence_kind="simulation",
            now_utc=REPLAY_NOW,
        )
        self.assertEqual(first["status"], "available")
        self.assertIsNone(first["reason"])
        self.assertEqual(first["evidence_kind"], "simulation")
        self.assertEqual(first["probability_claim_status"], PROBABILITY_CLAIM_STATUS)
        self.assertFalse(first["silent_fallback_permitted"])
        self.assertFalse(first["ensemble_mean_substituted"])
        self.assertEqual(first["display_timezone"], "America/St_Johns")
        self.assertEqual(first["window"]["valid_start_local"]["zone"], "NST")
        self.assertEqual(first["cache"]["network_fetches"], 4)
        self.assertEqual(first["cache"]["cache_hits"], 0)
        self.assertEqual(len(calls), 4)

        ident = first["member_identity"]
        self.assertEqual(ident["expected_member_count"], 64)
        self.assertEqual(ident["paired_complete_members"], 64)
        self.assertEqual(ident["paired_complete_member_ids"], list(MEMBERS))
        self.assertEqual(ident["paired_complete_member_labels"], list(MEMBER_LABELS))
        self.assertEqual(ident["missing_member_count"], 0)
        self.assertEqual(ident["missing_member_ids"], [])
        self.assertEqual(ident["missing_mass"]["exact"], "0/1")
        self.assertEqual(ident["missing_mass"]["numerator"], 0)
        self.assertEqual(ident["missing_mass"]["denominator"], 64)
        self.assertEqual(ident["present_mass"]["numerator"], 64)
        self.assertTrue(ident["mass_conservation_ok"])

        # Native trajectory values match verbatim and statistics remain strictly separated.
        self.assertAlmostEqual(
            first["trajectories"]["member-63"]["whitbourne"]["temperature_2m"][REPLAY_END],
            _synth_value("temperature_2m", 63, 1, 1),
        )
        self.assertFalse(first["statistics"]["is_native_trajectory"])
        self.assertEqual(first["statistics"]["role"], "descriptive_summary_only")
        self.assertTrue(first["statistics"]["never_substitute_for_missing_members"])
        stat_cell = first["statistics"]["by_site"]["st-johns"]["total_cloud_cover"][REPLAY_START]
        self.assertFalse(stat_cell["partial_sample_warning"])
        self.assertIsNotNone(stat_cell["complete_ensemble_mean"])
        self.assertEqual(stat_cell["available_member_count"], 64)
        self.assertEqual(stat_cell["missing_mass"]["numerator"], 0)

        # Second identical request reuses the private SQLite cache with 0 network fetches.
        second = refresh_wn3_candidates(
            self.policy,
            window=window,
            sites=DEFAULT_SITES,
            fields=fields,
            revision=SYNTH_REV,
            fetch_slice=self._fetcher(calls=calls),
            expires_utc=REPLAY_EXPIRES,
            pricing=FREE_PRICING,
            rights=SYNTH_RIGHTS,
            evidence_kind="simulation",
            now_utc=REPLAY_NOW,
        )
        self.assertEqual(second["status"], "available")
        self.assertEqual(second["cache"]["network_fetches"], 0)
        self.assertEqual(second["cache"]["cache_hits"], 4)
        self.assertEqual(len(calls), 4)

    def test_single_member_removed_at_one_site_preserves_missing_mass_and_never_substitutes_mean(self) -> None:
        window = _make_window()
        drops = {("whitbourne", "total_cloud_cover"): {(17, 0)}}
        result = refresh_wn3_candidates(
            self.policy,
            window=window,
            sites=DEFAULT_SITES,
            fields=("total_cloud_cover",),
            revision=SYNTH_REV,
            fetch_slice=self._fetcher(drops=drops),
            expires_utc=REPLAY_EXPIRES,
            pricing=FREE_PRICING,
            rights=SYNTH_RIGHTS,
            evidence_kind="simulation",
            now_utc=REPLAY_NOW,
        )
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["reason"], "missing_members")
        self.assertFalse(result["ensemble_mean_substituted"])

        ident = result["member_identity"]
        self.assertEqual(ident["paired_complete_members"], 63)
        self.assertEqual(ident["missing_member_count"], 1)
        self.assertEqual(ident["missing_member_ids"], [17])
        self.assertEqual(ident["missing_member_labels"], ["member-17"])
        self.assertEqual(ident["present_mass"]["numerator"], 63)
        self.assertEqual(ident["present_mass"]["denominator"], 64)
        self.assertEqual(ident["present_mass"]["exact"], "63/64")
        self.assertEqual(ident["missing_mass"]["numerator"], 1)
        self.assertEqual(ident["missing_mass"]["denominator"], 64)
        self.assertEqual(ident["missing_mass"]["exact"], "1/64")
        self.assertAlmostEqual(ident["missing_mass"]["value"], 1 / 64)
        self.assertTrue(ident["mass_conservation_ok"])

        # Missing slot in trajectory MUST remain None (never replaced with mean).
        self.assertIsNone(result["trajectories"]["member-17"]["whitbourne"]["total_cloud_cover"][REPLAY_START])
        # Same member at the other site and other hour remains intact!
        self.assertAlmostEqual(
            result["trajectories"]["member-17"]["st-johns"]["total_cloud_cover"][REPLAY_START],
            _synth_value("total_cloud_cover", 17, 0, 0),
        )
        self.assertAlmostEqual(
            result["trajectories"]["member-17"]["whitbourne"]["total_cloud_cover"][REPLAY_END],
            _synth_value("total_cloud_cover", 17, 1, 1),
        )
        # Gap detail pinpoints exact member/site/field/time.
        self.assertEqual(len(ident["member_gaps"]), 1)
        gap = ident["member_gaps"][0]
        self.assertEqual(gap["member_id"], 17)
        self.assertEqual(gap["site_id"], "whitbourne")
        self.assertEqual(gap["field"], "total_cloud_cover")
        self.assertEqual(gap["valid_utc"], REPLAY_START)

        # Descriptive statistics explicitly withhold complete_ensemble_mean and warn.
        wb_stat = result["statistics"]["by_site"]["whitbourne"]["total_cloud_cover"][REPLAY_START]
        self.assertEqual(wb_stat["available_member_count"], 63)
        self.assertEqual(wb_stat["missing_member_count"], 1)
        self.assertEqual(wb_stat["missing_mass"]["exact"], "1/64")
        self.assertTrue(wb_stat["partial_sample_warning"])
        self.assertIsNone(wb_stat["complete_ensemble_mean"])
        expected_present_mean = sum(
            _synth_value("total_cloud_cover", m, 0, 1) for m in MEMBERS if m != 17
        ) / 63
        self.assertAlmostEqual(wb_stat["mean_over_present_members_only"], expected_present_mean)

        # Distinct missing members at different sites accumulate paired missing mass (2/64 = 1/32).
        rev2 = "rev-20261223-two-missing"
        drops2 = {
            ("st-johns", "total_cloud_cover"): {(5, 0)},
            ("whitbourne", "total_cloud_cover"): {(17, 1)},
        }

        def fetch2(site: CandidateSite, field: str, w: WN3EventWindow) -> FetchResult:
            s_idx = 0 if site.site_id == "st-johns" else 1
            payload = encode_slice_payload(
                site=site,
                field=field,
                units="1",
                run_utc=w.run_utc,
                revision=rev2,
                valid_times_utc=w.valid_times_utc,
                member_values=_synth_member_map(field, w, s_idx, drop=drops2.get((site.site_id, field))),
                evidence_kind="simulation",
            )
            return FetchResult(payload=payload, received_utc=REPLAY_RECEIVED, expires_utc=REPLAY_EXPIRES, units="1")

        res2 = refresh_wn3_candidates(
            self.policy,
            window=window,
            sites=DEFAULT_SITES,
            fields=("total_cloud_cover",),
            revision=rev2,
            fetch_slice=fetch2,
            expires_utc=REPLAY_EXPIRES,
            pricing=FREE_PRICING,
            rights=SYNTH_RIGHTS,
            evidence_kind="simulation",
            now_utc=REPLAY_NOW,
        )
        self.assertEqual(res2["member_identity"]["paired_complete_members"], 62)
        self.assertEqual(res2["member_identity"]["missing_member_ids"], [5, 17])
        self.assertEqual(res2["member_identity"]["missing_mass"]["numerator"], 2)
        self.assertEqual(res2["member_identity"]["missing_mass"]["exact"], "1/32")

    def test_single_flight_deduplicates_concurrent_refresh(self) -> None:
        window = _make_window()
        lock = threading.Lock()
        call_count = 0
        entered = threading.Event()
        release = threading.Event()

        def slow_fetch(site: CandidateSite, field: str, w: WN3EventWindow) -> FetchResult:
            nonlocal call_count
            with lock:
                call_count += 1
            entered.set()
            release.wait(timeout=5.0)
            payload = encode_slice_payload(
                site=site,
                field=field,
                units="1",
                run_utc=w.run_utc,
                revision=SYNTH_REV,
                valid_times_utc=w.valid_times_utc,
                member_values=_synth_member_map(field, w, 0),
                evidence_kind="simulation",
            )
            return FetchResult(payload=payload, received_utc=REPLAY_RECEIVED, expires_utc=REPLAY_EXPIRES, units="1")

        def worker():
            return refresh_wn3_candidates(
                self.policy,
                window=window,
                sites=(ST_JOHNS,),
                fields=("total_cloud_cover",),
                revision=SYNTH_REV,
                fetch_slice=slow_fetch,
                expires_utc=REPLAY_EXPIRES,
                pricing=FREE_PRICING,
                rights=SYNTH_RIGHTS,
                evidence_kind="simulation",
                now_utc=REPLAY_NOW,
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(worker)
            self.assertTrue(entered.wait(timeout=5.0))
            f2 = pool.submit(worker)
            threading.Event().wait(0.05)
            release.set()
            r1, r2 = f1.result(), f2.result()

        self.assertEqual(call_count, 1)
        self.assertEqual(r1["status"], "available")
        self.assertEqual(r2["status"], "available")
        self.assertEqual(r1["cache"]["network_fetches"] + r2["cache"]["network_fetches"], 1)
        self.assertEqual(r1["cache"]["shared_inflight"] + r2["cache"]["shared_inflight"], 1)

    def test_pre_network_budget_pricing_expiry_revocation_and_cutoff_gates(self) -> None:
        window = _make_window()
        calls: list[tuple[str, str]] = []

        # M6 cap guard refuses ceiling above $20 USD.
        with self.assertRaises(WN3RefreshError) as ctx:
            bounded_wn3_ceilings(max_cost_usd=Decimal("20.01"))
        self.assertEqual(ctx.exception.code, "cost_ceiling_exceeds_m6_cap")
        self.assertEqual(bounded_wn3_ceilings(max_cost_usd=M6_MAX_COST_USD).max_cost_usd, M6_MAX_COST_USD)

        # Unpriced transfer rejected pre-network.
        unpriced = PricingDeclaration(pricing_model="unpriced", estimated_cost_usd=0, unit_rate_usd=0)
        res_unpriced = refresh_wn3_candidates(
            self.policy,
            window=window,
            sites=(ST_JOHNS,),
            fields=("total_cloud_cover",),
            revision="rev-unpriced",
            fetch_slice=self._fetcher(calls=calls),
            expires_utc=REPLAY_EXPIRES,
            pricing=unpriced,
            rights=SYNTH_RIGHTS,
            now_utc=REPLAY_NOW,
        )
        self.assertEqual(res_unpriced["status"], "unavailable")
        self.assertEqual(res_unpriced["reason"], "unpriced_transfer")
        self.assertEqual(calls, [])

        # Over-budget priced transfer rejected pre-network ($0 default ceiling).
        priced = PricingDeclaration(
            pricing_model="priced",
            currency="USD",
            unit_rate_usd="0.01",
            unit="request",
            estimated_cost_usd="0.01",
            pricing_evidence="GCS egress estimate",
        )
        res_budget = refresh_wn3_candidates(
            self.policy,
            window=window,
            sites=(ST_JOHNS,),
            fields=("total_cloud_cover",),
            revision="rev-priced",
            fetch_slice=self._fetcher(calls=calls),
            expires_utc=REPLAY_EXPIRES,
            pricing=priced,
            rights=SYNTH_RIGHTS,
            now_utc=REPLAY_NOW,
        )
        self.assertEqual(res_budget["status"], "unavailable")
        self.assertEqual(res_budget["reason"], "cost_limit_exceeded")
        self.assertEqual(calls, [])

        # Expired request rejected pre-network.
        res_expired_req = refresh_wn3_candidates(
            self.policy,
            window=window,
            sites=(ST_JOHNS,),
            fields=("total_cloud_cover",),
            revision="rev-expired-req",
            fetch_slice=self._fetcher(calls=calls),
            expires_utc="2026-12-23T20:00:00Z",
            pricing=FREE_PRICING,
            rights=SYNTH_RIGHTS,
            now_utc=REPLAY_NOW,
        )
        self.assertEqual(res_expired_req["status"], "unavailable")
        self.assertEqual(res_expired_req["reason"], "expired_request")
        self.assertEqual(calls, [])

        # Late receipt after decision_cutoff_utc MUST NOT leak into earlier decision (ADR 0001).
        res_late = refresh_wn3_candidates(
            self.policy,
            window=window,
            sites=(ST_JOHNS,),
            fields=("total_cloud_cover",),
            revision="rev-late",
            fetch_slice=self._fetcher(calls=calls, received_utc="2026-12-23T21:05:00Z", revision="rev-late"),
            expires_utc=REPLAY_EXPIRES,
            pricing=FREE_PRICING,
            rights=SYNTH_RIGHTS,
            evidence_kind="simulation",
            now_utc=REPLAY_NOW,
        )
        self.assertEqual(res_late["status"], "unavailable")
        self.assertEqual(res_late["reason"], "receipt_after_cutoff")
        self.assertEqual(res_late["member_identity"]["paired_complete_members"], 0)
        self.assertEqual(res_late["member_identity"]["missing_mass"]["exact"], "1/1")
        self.assertIsNone(res_late["trajectories"]["member-00"]["st-johns"]["total_cloud_cover"][REPLAY_START])

        # Revoked provider rejected pre-network.
        self.policy.revoke_provider("weathernext-3", "test revocation", now_utc=REPLAY_NOW)
        res_revoked = refresh_wn3_candidates(
            self.policy,
            window=window,
            sites=(ST_JOHNS,),
            fields=("total_cloud_cover",),
            revision="rev-revoked",
            fetch_slice=self._fetcher(calls=calls),
            expires_utc=REPLAY_EXPIRES,
            pricing=FREE_PRICING,
            rights=SYNTH_RIGHTS,
            now_utc=REPLAY_NOW,
        )
        self.assertEqual(res_revoked["status"], "unavailable")
        self.assertEqual(res_revoked["reason"], "rights_revoked")
        self.assertEqual(len(calls), 1)  # Only the rev-late fetch ran.

    def test_missing_stale_corrupt_and_no_silent_fallback(self) -> None:
        window = _make_window()

        # Cache-only missing field returns unavailable without inventing weather.
        missing = refresh_wn3_candidates(
            self.policy,
            window=window,
            sites=DEFAULT_SITES,
            fields=("total_cloud_cover", "temperature_2m"),
            revision=SYNTH_REV,
            cache_only=True,
            now_utc=REPLAY_NOW,
        )
        self.assertEqual(missing["status"], "unavailable")
        self.assertEqual(missing["reason"], "missing")
        self.assertEqual(missing["missing_fields"], ["temperature_2m", "total_cloud_cover"])
        self.assertFalse(missing["silent_fallback_permitted"])
        self.assertEqual(missing["next_check"]["status"], "window_started")
        missing_future = refresh_wn3_candidates(
            self.policy,
            window=_make_window(valid_start_utc="2026-12-23T22:00:00Z", valid_end_utc="2026-12-23T23:00:00Z"),
            sites=(ST_JOHNS,),
            fields=("total_cloud_cover",),
            revision=SYNTH_REV,
            cache_only=True,
            now_utc="2026-12-23T20:00:00Z",
        )
        self.assertIsNotNone(missing_future["next_check"]["next_check_utc"])

        # Expired cached record returns expired/unavailable.
        refresh_wn3_candidates(
            self.policy,
            window=window,
            sites=(ST_JOHNS,),
            fields=("total_cloud_cover",),
            revision="rev-will-expire",
            fetch_slice=self._fetcher(expires_utc="2026-12-23T22:00:00Z", revision="rev-will-expire"),
            expires_utc="2026-12-23T22:00:00Z",
            pricing=FREE_PRICING,
            rights=SYNTH_RIGHTS,
            evidence_kind="simulation",
            now_utc=REPLAY_NOW,
        )
        expired = refresh_wn3_candidates(
            self.policy,
            window=window,
            sites=(ST_JOHNS,),
            fields=("total_cloud_cover",),
            revision="rev-will-expire",
            cache_only=True,
            now_utc="2026-12-23T22:01:00Z",
        )
        self.assertEqual(expired["status"], "unavailable")
        self.assertEqual(expired["reason"], "snapshot_expired")
        self.assertEqual(expired["cache"]["slices"][0]["freshness_status"], "expired")

        # Corrupt JSON payload rejected cleanly with no fallback.
        corrupt = refresh_wn3_candidates(
            self.policy,
            window=window,
            sites=(ST_JOHNS,),
            fields=("total_cloud_cover",),
            revision="rev-corrupt",
            fetch_slice=lambda s, f, w: FetchResult(
                payload=b"{not-valid-json",
                received_utc=REPLAY_RECEIVED,
                expires_utc=REPLAY_EXPIRES,
                units="1",
            ),
            expires_utc=REPLAY_EXPIRES,
            pricing=FREE_PRICING,
            rights=SYNTH_RIGHTS,
            evidence_kind="simulation",
            now_utc=REPLAY_NOW,
        )
        self.assertEqual(corrupt["status"], "unavailable")
        self.assertEqual(corrupt["reason"], "corrupt_payload")

        # Corrupt units, out-of-range value, non-canonical member IDs, mean-substitution claim.
        good_bytes = encode_slice_payload(
            site=ST_JOHNS,
            field="temperature_2m",
            units="K",
            run_utc=window.run_utc,
            revision=SYNTH_REV,
            valid_times_utc=window.valid_times_utc,
            member_values=_synth_member_map("temperature_2m", window, 0),
            evidence_kind="simulation",
        )
        good_doc = json.loads(good_bytes)

        bad_units = dict(good_doc, units="C")
        with self.assertRaises(WN3RefreshError) as ctx:
            decode_and_validate_slice_payload(
                json.dumps(bad_units).encode(),
                expected_site=ST_JOHNS,
                expected_field="temperature_2m",
                expected_run_utc=window.run_utc,
                expected_valid_times_utc=window.valid_times_utc,
            )
        self.assertEqual(ctx.exception.code, "invalid_units")

        bad_val_doc = json.loads(good_bytes)
        bad_val_doc["values"]["member-00"][0] = 900.0
        with self.assertRaises(WN3RefreshError) as ctx:
            decode_and_validate_slice_payload(
                json.dumps(bad_val_doc).encode(),
                expected_site=ST_JOHNS,
                expected_field="temperature_2m",
                expected_run_utc=window.run_utc,
                expected_valid_times_utc=window.valid_times_utc,
            )
        self.assertEqual(ctx.exception.code, "invalid_value")

        bad_members_doc = json.loads(good_bytes)
        bad_members_doc["member_ids"] = list(range(63))
        with self.assertRaises(WN3RefreshError) as ctx:
            decode_and_validate_slice_payload(
                json.dumps(bad_members_doc).encode(),
                expected_site=ST_JOHNS,
                expected_field="temperature_2m",
                expected_run_utc=window.run_utc,
                expected_valid_times_utc=window.valid_times_utc,
            )
        self.assertEqual(ctx.exception.code, "invalid_member_identity")

        mean_sub_doc = json.loads(good_bytes)
        mean_sub_doc["ensemble_mean_substituted"] = True
        with self.assertRaises(WN3RefreshError) as ctx:
            decode_and_validate_slice_payload(
                json.dumps(mean_sub_doc).encode(),
                expected_site=ST_JOHNS,
                expected_field="temperature_2m",
                expected_run_utc=window.run_utc,
                expected_valid_times_utc=window.valid_times_utc,
            )
        self.assertEqual(ctx.exception.code, "ensemble_mean_forbidden")

        # Raw private coordinates rejected in site_id.
        for bad_site in ("12.34,-56.78", "lat=12.34_lon=-56.78"):
            with self.assertRaises(WN3RefreshError) as ctx:
                CandidateSite(bad_site, 4956673)
            self.assertEqual(ctx.exception.code, "private_coordinates_forbidden")

    def test_out_of_horizon_and_lead_boundary_overlap(self) -> None:
        # Completely beyond 360h forecast horizon: 0 network fetches + next useful check.
        distant = WN3EventWindow(
            run_utc="2026-12-22T18:00:00Z",
            valid_start_utc="2027-01-10T01:00:00Z",
            valid_end_utc="2027-01-10T02:00:00Z",
            decision_cutoff_utc=REPLAY_CUTOFF,
        )
        self.assertTrue(distant.completely_out_of_horizon)
        self.assertEqual(distant.lead_range_boundary, "beyond_horizon")
        calls: list[tuple[str, str]] = []
        res_distant = refresh_wn3_candidates(
            self.policy,
            window=distant,
            sites=DEFAULT_SITES,
            fields=("total_cloud_cover",),
            revision=SYNTH_REV,
            fetch_slice=self._fetcher(calls=calls),
            expires_utc=REPLAY_EXPIRES,
            pricing=FREE_PRICING,
            rights=SYNTH_RIGHTS,
            now_utc=REPLAY_NOW,
        )
        self.assertEqual(res_distant["status"], "unavailable")
        self.assertEqual(res_distant["reason"], "out_of_horizon")
        self.assertEqual(res_distant["cache"]["network_fetches"], 0)
        self.assertEqual(calls, [])
        self.assertIsNotNone(res_distant["next_check"]["next_check_utc"])
        self.assertEqual(res_distant["next_check"]["display_timezone"], "America/St_Johns")

        # Partial boundary overlap across lead 360 -> 361.
        boundary = WN3EventWindow(
            run_utc="2026-12-22T18:00:00Z",
            valid_start_utc="2027-01-06T17:00:00Z",  # lead 359
            valid_end_utc="2027-01-06T19:00:00Z",    # lead 361
            decision_cutoff_utc=REPLAY_CUTOFF,
        )
        self.assertEqual(boundary.lead_range_boundary, "partial_boundary_overlap")
        self.assertEqual(boundary.in_horizon_leads, (359, 360))
        self.assertEqual(boundary.out_of_horizon_leads, (361,))
        res_boundary = refresh_wn3_candidates(
            self.policy,
            window=boundary,
            sites=(ST_JOHNS,),
            fields=("total_cloud_cover",),
            revision="rev-boundary",
            fetch_slice=self._fetcher(revision="rev-boundary"),
            expires_utc=REPLAY_EXPIRES,
            pricing=FREE_PRICING,
            rights=SYNTH_RIGHTS,
            evidence_kind="simulation",
            now_utc=REPLAY_NOW,
        )
        self.assertEqual(res_boundary["status"], "partial")
        self.assertEqual(res_boundary["reason"], "partial_boundary_overlap")
        self.assertIsNone(
            res_boundary["trajectories"]["member-00"]["st-johns"]["total_cloud_cover"]["2027-01-06T19:00:00Z"]
        )
        self.assertEqual(res_boundary["member_identity"]["missing_member_count"], 64)

        # Window > 360h rejected outright.
        with self.assertRaises(WN3RefreshError) as ctx:
            WN3EventWindow(
                run_utc="2026-12-22T18:00:00Z",
                valid_start_utc="2026-12-22T19:00:00Z",
                valid_end_utc="2027-01-07T19:00:00Z",
                decision_cutoff_utc=REPLAY_CUTOFF,
            )
        self.assertEqual(ctx.exception.code, "window_too_large")

    def test_retained_fixture_db_positive_nan_mask_cutoff_expiry_and_corruption(self) -> None:
        # 1) Positive retained replay with 1 NaN member at whitbourne -> 63/64 missing mass preserved.
        db_path = self.tmp_path / "retained-ok.sqlite"
        rev = _make_retained_fixture_db(
            db_path,
            nan_slots=[(27, "total_cloud_cover", 42, 1)],
        )
        ok = read_retained_wn3_slice(
            db_path,
            run_utc=REPLAY_RUN,
            revision=rev,
            sites=DEFAULT_SITES,
            fields=("total_cloud_cover", "temperature_2m"),
            valid_start_utc=REPLAY_START,
            valid_end_utc=REPLAY_END,
            decision_cutoff_utc=REPLAY_CUTOFF,
            now_utc=REPLAY_NOW,
        )
        self.assertEqual(ok["evidence_kind"], "retained")
        self.assertEqual(ok["status"], "partial")
        self.assertEqual(ok["member_identity"]["paired_complete_members"], 63)
        self.assertEqual(ok["member_identity"]["missing_member_ids"], [42])
        self.assertEqual(ok["member_identity"]["missing_mass"]["exact"], "1/64")
        self.assertNotIn(str(db_path), json.dumps(ok))

        # 2) Cutoff earlier than band receipt excludes the band (ADR 0001).
        early = read_retained_wn3_slice(
            db_path,
            run_utc=REPLAY_RUN,
            revision=rev,
            sites=DEFAULT_SITES,
            fields=("total_cloud_cover",),
            valid_start_utc=REPLAY_START,
            valid_end_utc=REPLAY_END,
            decision_cutoff_utc="2026-12-23T02:00:00Z",
            now_utc=REPLAY_NOW,
        )
        self.assertEqual(early["status"], "unavailable")
        self.assertEqual(early["reason"], "receipt_after_cutoff")
        self.assertEqual(early["member_identity"]["paired_complete_members"], 0)

        # 3) Expired snapshot rejected.
        exp_db = self.tmp_path / "retained-exp.sqlite"
        _make_retained_fixture_db(exp_db, expires="2026-12-23T20:00:00Z")
        exp = read_retained_wn3_slice(
            exp_db,
            run_utc=REPLAY_RUN,
            revision=rev,
            sites=DEFAULT_SITES,
            fields=("total_cloud_cover",),
            valid_start_utc=REPLAY_START,
            valid_end_utc=REPLAY_END,
            decision_cutoff_utc=REPLAY_CUTOFF,
            now_utc=REPLAY_NOW,
        )
        self.assertEqual(exp["status"], "unavailable")
        self.assertEqual(exp["reason"], "snapshot_expired")

        # 4) Corrupt payload byte length & invalid units rejected.
        corrupt_db = self.tmp_path / "retained-corrupt.sqlite"
        _make_retained_fixture_db(
            corrupt_db,
            units_override={"temperature_2m": "C"},
            corrupt_payload_for=(27, "total_cloud_cover"),
        )
        bad = read_retained_wn3_slice(
            corrupt_db,
            run_utc=REPLAY_RUN,
            revision=rev,
            sites=DEFAULT_SITES,
            fields=("total_cloud_cover", "temperature_2m"),
            valid_start_utc=REPLAY_START,
            valid_end_utc=REPLAY_END,
            decision_cutoff_utc=REPLAY_CUTOFF,
            now_utc=REPLAY_NOW,
        )
        self.assertEqual(bad["status"], "partial")
        self.assertIn("temperature_2m", bad["missing_fields"])
        self.assertEqual(bad["member_identity"]["paired_complete_members"], 0)

        # 5) Baseline comparison helper omits raw weather values.
        cmp = compare_with_pinned_baseline(ok, early)
        self.assertEqual(cmp["paired_complete_members_delta"], 63)
        self.assertEqual(cmp["missing_mass_delta_exact"], "-63/64")
        self.assertFalse(cmp["ensemble_mean_substituted"])
        self.assertEqual(cmp["probability_claim_status"], PROBABILITY_CLAIM_STATUS)

    @unittest.skipUnless(LOCAL_RETAINED_DB.exists(), "local retained m5-wn3.sqlite not present")
    def test_local_retained_m5_wn3_immutable_replay(self) -> None:
        with closing(sqlite3.connect(f"{LOCAL_RETAINED_DB.as_uri()}?mode=ro&immutable=1", uri=True)) as db:
            rows = db.execute("SELECT revision, metadata FROM snapshots").fetchall()
        full_rev = next(
            rev for rev, raw in rows if len(json.loads(raw)["available_leads"]) == 360
        )
        result = read_retained_wn3_slice(
            LOCAL_RETAINED_DB,
            run_utc="2026-12-22T18:00:00Z",
            revision=full_rev,
            sites=DEFAULT_SITES,
            fields=FIELDS,
            valid_start_utc=REPLAY_START,
            valid_end_utc=REPLAY_END,
            decision_cutoff_utc=REPLAY_CUTOFF,
            now_utc=REPLAY_NOW,
        )
        self.assertEqual(result["evidence_kind"], "retained")
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["member_identity"]["paired_complete_members"], 64)
        self.assertEqual(result["member_identity"]["missing_mass"]["numerator"], 0)
        self.assertFalse(result["ensemble_mean_substituted"])
        self.assertFalse(result["statistics"]["is_native_trajectory"])
        self.assertEqual(result["probability_claim_status"], PROBABILITY_CLAIM_STATUS)
        self.assertNotIn(str(LOCAL_RETAINED_DB), json.dumps(result))
        for f in FIELDS:
            self.assertIn(result["units"][f], ALLOWED_FIELD_UNITS[f])

        # Earlier cutoff before retained receipt (03:36Z) MUST return unavailable.
        early = read_retained_wn3_slice(
            LOCAL_RETAINED_DB,
            run_utc="2026-12-22T18:00:00Z",
            revision=full_rev,
            sites=DEFAULT_SITES,
            fields=FIELDS,
            valid_start_utc=REPLAY_START,
            valid_end_utc=REPLAY_END,
            decision_cutoff_utc="2026-12-23T02:00:00Z",
            now_utc=REPLAY_NOW,
        )
        self.assertEqual(early["status"], "unavailable")
        self.assertEqual(early["reason"], "receipt_after_cutoff")

    def test_status_summary_and_route(self) -> None:
        summary = wn3_refresh_summary()
        self.assertEqual(summary["schema_version"], WN3_REFRESH_SCHEMA_VERSION)
        self.assertEqual(summary["slice_payload_schema_version"], SLICE_PAYLOAD_SCHEMA_VERSION)
        self.assertEqual(summary["member_count"], MEMBER_COUNT)
        self.assertEqual(summary["default_ceilings"]["max_cost_usd"], "0")
        self.assertEqual(summary["m6_max_cost_usd"], "20")
        self.assertTrue(summary["preserves_missing_mass"])
        self.assertTrue(summary["separates_statistics_from_trajectories"])
        self.assertFalse(summary["ensemble_mean_substituted"])
        self.assertFalse(summary["silent_fallback_permitted"])
        self.assertEqual(summary["probability_claim_status"], PROBABILITY_CLAIM_STATUS)

        client = TestClient(create_app())
        resp = client.get("/avalon/wn3/refresh/status")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers["cache-control"], "no-store")
        body = resp.json()
        self.assertEqual(body["schema_version"], WN3_REFRESH_SCHEMA_VERSION)
        self.assertEqual(body["member_count"], 64)
        self.assertNotIn(str(self.cache_db), resp.text)
        self.assertNotIn("m5-wn3.sqlite", resp.text)
        self.assertEqual(client.get("/avalon/wn3/refresh/status?bad=1").status_code, 400)
        self.assertEqual(
            client.get("/avalon/wn3/refresh/status", headers={"Origin": "https://evil.invalid"}).status_code,
            403,
        )


if __name__ == "__main__":
    unittest.main()
