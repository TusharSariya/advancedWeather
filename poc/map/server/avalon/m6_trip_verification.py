"""End-to-end offline M6.7.1 (#849) real-trip and distant-event verifier.

Traces retained provider records (immutable read-only SQLite stores) through
the live M6 Avalon pipeline — observing plan, EventIndex / Horizons / eclipse /
aurora adapters, weather check schedule, site shortlist, #738 local OSM/OSRM
routing, viewing direction, V4 live scenarios, event success, and live V4
decision — while keeping retained provider data strictly distinct from
simulations and never fabricating a simulated winner for release evidence.

Zero external network requests, $0 spend, zero raw payloads or private
coordinates emitted.
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
from fractions import Fraction
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from typing import Any

from .aurora_adapter import load_retained_ovation_edition
from .eclipse_adapter import build_synthetic_eclipse_adapter
from .event_geometry import PUBLIC_SITES
from .observing_plan import PLAN_SCHEMA_VERSION
from .planets_moon_adapter import load_retained_sun_moon_series
from .v4_cloud_inputs import CLOUD_FIELDS
from .v4_replay import default_settings, local_guard, peak_rss_bytes, retained_parity

# Verified public timestamps (UTC). Display uses America/St_Johns.
M3_RUN_UTC = "2026-12-22T00:00:00Z"
M3_TARGET_UTC = "2026-12-23T01:00:00Z"  # 2026-12-22 21:30 NST
M4_RUN_UTC = "2026-12-22T18:00:00Z"
EARLY_CUTOFF_UTC = "2026-12-22T20:00:00Z"  # M3 + JPL eligible; M4 18Z + WN3 late
NEGATIVE_CUTOFF_UTC = "2026-12-23T21:00:00Z"  # #849 replay cutoff; OVATION expired
OVATION_FRESH_NOW_UTC = "2026-12-22T15:30:00Z"
OVATION_TARGET_UTC = "2026-12-22T16:25:00Z"
OVATION_EXPIRES_UTC = "2026-12-23T15:09:42Z"
DISTANT_ECLIPSE_ID = "distant-solar-eclipse-2027-08-02"
DISTANT_ECLIPSE_START_UTC = "2027-08-02T09:00:00Z"
DISTANT_ECLIPSE_END_UTC = "2027-08-02T11:30:00Z"
DISTANT_ECLIPSE_CHECK_REF_UTC = "2026-12-23T21:00:00Z"
PUBLIC_ANCHORS = ("st-johns", "whitbourne")
DISPLAY_TZ = "America/St_Johns"
HRDPS_ST_JOHNS_CELL = 2552475
HRDPS_WHITBOURNE_CELL = 2494042
OSRM_REFERENCE_PATH = (
    Path(__file__).resolve().parents[4]
    / "docs"
    / "experiments"
    / "m5"
    / "693-acquisition"
    / "738-routing"
    / "reference.json"
)
M3_STORE_DIR = Path.home() / ".advancedWeather" / "m3"
M4_CACHE_PATH = Path.home() / ".local" / "state" / "advancedWeather" / "m4-cache.sqlite"
M5_WN3_PATH = Path.home() / ".local" / "state" / "advancedWeather" / "m5-wn3.sqlite"


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def _parse_utc(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError(f"Timestamp must include timezone: {value}")
    return dt.astimezone(timezone.utc)


def _to_st_johns(utc_iso: str) -> str:
    from zoneinfo import ZoneInfo

    return _parse_utc(utc_iso).astimezone(ZoneInfo(DISPLAY_TZ)).isoformat()


def _load_m3_hrdps_trace(store_dir: Path = M3_STORE_DIR) -> dict[str, Any]:
    """Read M3 Dec 22 00Z HRDPS TCDC strictly read-only from ~/.advancedWeather/m3."""
    cat = store_dir / "catalogue.sqlite3"
    if not cat.is_file():
        return {"status": "unavailable", "reason": "m3_store_absent"}

    con = sqlite3.connect(cat.as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        row = con.execute("SELECT id, identity, receipt FROM packages LIMIT 1").fetchone()
    finally:
        con.close()
    _check(row is not None, "M3 catalogue has no retained packages")

    pkg_id, identity_raw, receipt_raw = row
    identity = json.loads(identity_raw)
    receipt = json.loads(receipt_raw)
    manifest = receipt["manifest"]
    full_receipt_utc = manifest["fullReceiptUtc"]
    _check(identity["provider"] == "HRDPS" and identity["run"] == M3_RUN_UTC,
           "Unexpected M3 package identity")
    _check(manifest.get("synthetic") is False, "M3 package must be real provider data")

    frames_by_valid: dict[str, dict[str, float]] = {}
    for frame in manifest["frames"]:
        ind = frame["independent"]
        sj = ind["stjohns"]
        wb = ind["whitbourne"]
        _check(sj["index"] == HRDPS_ST_JOHNS_CELL and wb["index"] == HRDPS_WHITBOURNE_CELL,
               "M3 HRDPS grid cell indices disagree")
        frames_by_valid[frame["validUtc"]] = {
            "st-johns": float(sj["value"]),
            "whitbourne": float(wb["value"]),
        }

    target = frames_by_valid[M3_TARGET_UTC]
    diff_pp = round(target["whitbourne"] - target["st-johns"], 3)
    _check(abs(target["st-johns"] - 98.975) < 1e-6, "M3 St. John's 01:00Z cloud mismatch")
    _check(abs(target["whitbourne"] - 82.775) < 1e-6, "M3 Whitbourne 01:00Z cloud mismatch")
    _check(abs(diff_pp - (-16.2)) < 1e-6, "M3 cloud difference mismatch")

    return {
        "status": "available",
        "evidence_kind": "retained",
        "provider": "ECCC HRDPS (2.5 km continental)",
        "run_utc": M3_RUN_UTC,
        "receipt_utc": full_receipt_utc,
        "release_utc": manifest.get("releaseUtc"),
        "valid_utc": M3_TARGET_UTC,
        "valid_st_johns": _to_st_johns(M3_TARGET_UTC),
        "units": manifest["units"],
        "package_sha256_prefix": str(pkg_id)[:12],
        "eligible_at_early_cutoff": _parse_utc(full_receipt_utc) <= _parse_utc(EARLY_CUTOFF_UTC),
        "cells": {"st-johns": HRDPS_ST_JOHNS_CELL, "whitbourne": HRDPS_WHITBOURNE_CELL},
        "target_cloud_pct": {
            "st-johns": round(target["st-johns"], 3),
            "whitbourne": round(target["whitbourne"], 3),
        },
        "whitbourne_minus_st_johns_pp": diff_pp,
        "frames_count": len(frames_by_valid),
        "attribution": manifest["attribution"],
        "probability_claim_status": "uncalibrated-withheld",
    }


def _load_m4_hrdps_18z_trace(cache_path: Path = M4_CACHE_PATH) -> dict[str, Any]:
    """Decode M4 Dec 22 18Z HRDPS full-grid GRIB2 TCDC strictly read-only."""
    if not cache_path.is_file():
        return {"status": "unavailable", "reason": "m4_cache_absent"}

    import eccodes
    import numpy as np

    target_valids = (
        "2026-12-23T01:00:00+00:00",
        "2026-12-23T03:00:00+00:00",
        "2026-12-23T22:00:00+00:00",
    )
    con = sqlite3.connect(cache_path.as_uri() + "?mode=ro&immutable=1", uri=True)
    readings: dict[str, dict[str, Any]] = {}
    try:
        for valid_iso in target_valids:
            row = con.execute(
                "SELECT key, receipt, expires, payload FROM objects "
                "WHERE source='HRDPS' AND region='full-grid' AND valid=? AND key LIKE '%TCDC%'",
                (valid_iso,),
            ).fetchone()
            _check(row is not None, f"Missing M4 HRDPS 18Z TCDC for {valid_iso}")
            key_raw, receipt_iso, expires_epoch, blob = row
            key = json.loads(key_raw)
            with tempfile.NamedTemporaryFile(delete=False) as tf:
                tf.write(blob)
                tmp_path = tf.name
            try:
                with open(tmp_path, "rb") as fh:
                    gid = eccodes.codes_grib_new_from_file(fh)
                    try:
                        vals = eccodes.codes_get_values(gid)
                        lats = eccodes.codes_get_array(gid, "latitudes")
                        lons = eccodes.codes_get_array(gid, "longitudes")
                        lons = np.where(lons > 180, lons - 360, lons)
                        per_site: dict[str, float] = {}
                        cell_indices: dict[str, int] = {}
                        for sid in PUBLIC_ANCHORS:
                            site = PUBLIC_SITES[sid]
                            dist2 = (lats - site.latitude_deg) ** 2 + (
                                (lons - site.longitude_deg) * np.cos(np.radians(site.latitude_deg))
                            ) ** 2
                            idx = int(np.argmin(dist2))
                            cell_indices[sid] = idx
                            per_site[sid] = round(float(vals[idx]), 3)
                    finally:
                        eccodes.codes_release(gid)
            finally:
                os.unlink(tmp_path)

            _check(
                cell_indices["st-johns"] == HRDPS_ST_JOHNS_CELL
                and cell_indices["whitbourne"] == HRDPS_WHITBOURNE_CELL,
                "M4 HRDPS 18Z grid cell indices disagree",
            )
            norm_valid = _parse_utc(valid_iso).isoformat().replace("+00:00", "Z")
            expires_iso = datetime.fromtimestamp(expires_epoch, tz=timezone.utc).isoformat().replace("+00:00", "Z")
            readings[norm_valid] = {
                "init_utc": _parse_utc(key["initialization"]).isoformat().replace("+00:00", "Z"),
                "receipt_utc": _parse_utc(receipt_iso).isoformat().replace("+00:00", "Z"),
                "expires_utc": expires_iso,
                "valid_st_johns": _to_st_johns(norm_valid),
                "cloud_pct": per_site,
                "whitbourne_minus_st_johns_pp": round(per_site["whitbourne"] - per_site["st-johns"], 3),
                "eligible_at_early_cutoff": _parse_utc(receipt_iso) <= _parse_utc(EARLY_CUTOFF_UTC),
                "eligible_at_negative_cutoff": _parse_utc(receipt_iso) <= _parse_utc(NEGATIVE_CUTOFF_UTC),
            }
    finally:
        con.close()

    return {
        "status": "available",
        "evidence_kind": "retained",
        "provider": "ECCC HRDPS (2.5 km continental, 18Z run)",
        "run_utc": M4_RUN_UTC,
        "units": "%",
        "cells": {"st-johns": HRDPS_ST_JOHNS_CELL, "whitbourne": HRDPS_WHITBOURNE_CELL},
        "readings": readings,
        "attribution": "Data Source: Environment and Climate Change Canada",
        "probability_claim_status": "uncalibrated-withheld",
    }


def _load_horizons_sun_moon_trace() -> dict[str, Any]:
    """Load retained JPL Horizons DE441 Sun/Moon via planets_moon_adapter."""
    if not M4_CACHE_PATH.is_file():
        return {"status": "unavailable", "reason": "m4_cache_absent"}
    series, status = load_retained_sun_moon_series(site_ids=PUBLIC_ANCHORS)
    if not series:
        return {"status": "unavailable", "reason": "horizons_series_absent", "loader_status": status}

    at_01z: dict[str, dict[str, dict[str, float]]] = {"sun": {}, "moon": {}}
    receipts: set[str] = set()
    expires: set[str] = set()
    for item in series:
        receipts.add(item.received_utc)
        if item.expires_utc:
            expires.add(item.expires_utc)
        for pt in item.samples:
            if pt.valid_utc == M3_TARGET_UTC:
                at_01z[item.target_id][item.site_id] = {
                    "azimuth_deg": round(float(pt.azimuth_deg), 3),
                    "altitude_deg": round(float(pt.altitude_deg), 3),
                }
    _check(
        set(at_01z["moon"]) == set(PUBLIC_ANCHORS) and set(at_01z["sun"]) == set(PUBLIC_ANCHORS),
        "Missing Horizons Sun/Moon geometry at 2026-12-23T01:00:00Z",
    )
    _check(at_01z["moon"]["st-johns"]["altitude_deg"] > 50.0, "Moon expected high above horizon")
    _check(at_01z["sun"]["st-johns"]["altitude_deg"] < -18.0, "Expected astronomical darkness")
    earliest_receipt = min(receipts)
    return {
        "status": "available",
        "evidence_kind": "retained",
        "provider": "NASA/JPL Horizons (DE441 airless topocentric)",
        "loader_status": status,
        "valid_utc": M3_TARGET_UTC,
        "valid_st_johns": _to_st_johns(M3_TARGET_UTC),
        "receipt_utc_range": [min(receipts), max(receipts)],
        "expires_utc": min(expires) if expires else None,
        "eligible_at_early_cutoff": _parse_utc(earliest_receipt) <= _parse_utc(EARLY_CUTOFF_UTC),
        "geometry_at_01z": at_01z,
    }


def _load_wn3_windows_trace(wn3_path: Path = M5_WN3_PATH) -> dict[str, Any]:
    """Verify native 64-member WeatherNext 3 exact-union coverage across 3 windows."""
    if not wn3_path.is_file():
        return {"status": "unavailable", "reason": "m5_wn3_absent"}

    from m4.wn3.expanded import ALIASES, ExpandedIndex

    windows = {
        "overlap_01z_02z_leads_7_8": (7, 8),
        "pinned_751_11z_12z_leads_17_18": (17, 18),
        "dec23_evening_22z_23z_leads_28_29": (28, 29),
    }
    summary: dict[str, Any] = {}
    with ExpandedIndex(wn3_path) as index:
        pins = [row for row in index.snapshots() if row["available_leads"] == list(range(1, 361))]
        _check(len(pins) == 1, "Expected one full 360-lead retained WN3 revision")
        pin = pins[0]
        run_dt = datetime.fromisoformat(pin["run"])
        cells = tuple(cell["id"] for cell in pin["cells"])
        towns = tuple(cell["alias"] for cell in pin["cells"])
        _check(towns == ALIASES == PUBLIC_ANCHORS, "WN3 anchor order mismatch")

        for name, (h_start, h_end) in windows.items():
            start_iso = (run_dt + timedelta(hours=h_start)).isoformat()
            end_iso = (run_dt + timedelta(hours=h_end)).isoformat()
            fresh = index.query(
                cutoff=pin["receipt"],
                run=pin["run"],
                revision=pin["revision"],
                cell_ids=cells,
                fields=CLOUD_FIELDS,
                start=start_iso,
                end=end_iso,
            )
            _check(fresh["counts"]["present"] == 1024, f"Expected 1024 values for {name}")
            _check(set(fresh["units"].values()) == {"1"}, f"Expected unit '1' for {name}")

            eligible = Counter()
            paired = 0
            first_hr_tcc: dict[str, list[float]] = {t: [] for t in towns}
            for member in fresh["values"]:
                ok_all = True
                for h_idx, hour in enumerate(member):
                    for town, values in zip(towns, zip(*hour, strict=True), strict=True):
                        *layers, total = [Fraction(str(v)) for v in values]
                        ok = all(0 <= v <= 1 for v in (*layers, total)) and max(layers) <= total <= sum(layers)
                        ok_all = ok_all and ok
                        eligible[town] += int(ok)
                        if h_idx == 0:
                            first_hr_tcc[town].append(float(total))
                paired += int(ok_all)

            summary[name] = {
                "start_utc": _parse_utc(start_iso).isoformat().replace("+00:00", "Z"),
                "end_utc": _parse_utc(end_iso).isoformat().replace("+00:00", "Z"),
                "start_st_johns": _to_st_johns(start_iso),
                "present_values": fresh["counts"]["present"],
                "members": len(fresh["members"]),
                "paired_complete_members": paired,
                "paired_missing_mass_fraction": round((64 - paired) / 64, 4),
                "eligible_frames_by_town": dict(eligible),
                "first_hour_mean_tcc_pct": {
                    t: round(sum(vs) / len(vs) * 100.0, 2) for t, vs in first_hr_tcc.items()
                },
            }

        early = index.query(
            cutoff=EARLY_CUTOFF_UTC,
            run=pin["run"],
            revision=pin["revision"],
            cell_ids=cells,
            fields=CLOUD_FIELDS,
            start=(run_dt + timedelta(hours=17)).isoformat(),
            end=(run_dt + timedelta(hours=18)).isoformat(),
        )
        missing = index.query(
            cutoff=pin["receipt"],
            run=pin["run"],
            revision="0" * 64,
            cell_ids=cells,
            fields=CLOUD_FIELDS,
            start=(run_dt + timedelta(hours=17)).isoformat(),
            end=(run_dt + timedelta(hours=18)).isoformat(),
        )
        _check(early["counts"]["present"] == 0, "Early cutoff must exclude late WN3 bands")
        _check(missing["counts"]["present"] == 0, "Unknown revision must return 0 values")

    _check(summary["pinned_751_11z_12z_leads_17_18"]["paired_complete_members"] == 36,
           "Pinned #751 paired count mismatch")
    _check(summary["dec23_evening_22z_23z_leads_28_29"]["paired_complete_members"] == 0,
           "Expected 0/64 paired complete at Dec 23 22Z-23Z")

    return {
        "status": "available",
        "evidence_kind": "retained",
        "provider": "Google WeatherNext 3 (64 native members)",
        "run_utc": _parse_utc(pin["run"]).isoformat().replace("+00:00", "Z"),
        "receipt_utc": _parse_utc(pin["receipt"]).isoformat().replace("+00:00", "Z"),
        "expires_utc": _parse_utc(pin["expires"]).isoformat().replace("+00:00", "Z"),
        "revision_prefix": pin["revision"][:12],
        "eligible_at_early_cutoff": _parse_utc(pin["receipt"]) <= _parse_utc(EARLY_CUTOFF_UTC),
        "early_cutoff_present_values": early["counts"]["present"],
        "unknown_revision_present_values": missing["counts"]["present"],
        "windows": summary,
        "probability_claim_status": "uncalibrated-withheld",
    }


def _verify_expired_aurora_trace() -> dict[str, Any]:
    """Verify retained NOAA SWPC OVATION is loaded fresh and suppressed when expired."""
    if not M4_CACHE_PATH.is_file():
        return {"status": "unavailable", "reason": "m4_cache_absent"}

    fresh = load_retained_ovation_edition(
        cache_path=M4_CACHE_PATH,
        now=_parse_utc(OVATION_FRESH_NOW_UTC),
    )
    expired = load_retained_ovation_edition(
        cache_path=M4_CACHE_PATH,
        now=_parse_utc(NEGATIVE_CUTOFF_UTC),
    )
    _check(fresh is not None, "Expected retained OVATION edition to load while unexpired")
    _check(expired is None, "Expired OVATION edition MUST be suppressed at 2026-12-23T21:00:00Z")

    readings = {sid: r.ovation_probability_pct for sid, r in fresh.site_readings.items()}
    _check(
        all(r.value_status == "native_zero" and r.available is True for r in fresh.site_readings.values()),
        "Expected native OVATION zero (distinct from missing)",
    )
    _check(all(v == 0 for v in readings.values()), "Expected native OVATION zero value")

    return {
        "status": "suppressed_expired",
        "evidence_kind": "retained",
        "provider": "NOAA/NWS SWPC OVATION",
        "edition_id": fresh.edition_id,
        "observation_utc": fresh.observation_utc,
        "forecast_target_utc": fresh.forecast_target_utc,
        "received_utc": fresh.received_utc,
        "expires_utc": fresh.expires_utc,
        "evaluated_at_utc": NEGATIVE_CUTOFF_UTC,
        "evaluated_at_st_johns": _to_st_johns(NEGATIVE_CUTOFF_UTC),
        "native_avalon_values_when_fresh": readings,
        "zero_distinct_from_missing": True,
        "loaded_when_fresh": True,
        "suppressed_when_expired": True,
        "stale_advice_shown": False,
    }


def _verify_live_m6_pipeline(client: Any, *, horizons: dict[str, Any], m3: dict[str, Any]) -> dict[str, Any]:
    """Drive real M6 FastAPI endpoints for plan, routing, direction, schedule, eclipse, and V4."""
    headers = {"content-type": "application/json"}

    # 1. Observing plan validation (Dec 23 Moon observing window)
    plan_payload = {
        "plan": {
            "schema_version": PLAN_SCHEMA_VERSION,
            "plan_id": "plan-m671-dec23-moon",
            "plan_kind": "live",
            "replay_ref": None,
            "event": {
                "event_id": "moon-2026-12-23-01z",
                "event_class": "planet",
                "target_id": "moon",
                "evidence_kind": "retained" if horizons["status"] == "available" else "simulation",
                "provider": {
                    "source_id": "jpl-horizons-de441",
                    "edition": "jpl-sun-moon-469",
                    "release_utc": None,
                    "receipt_utc": (
                        horizons["receipt_utc_range"][0]
                        if horizons["status"] == "available"
                        else "2026-12-22T18:11:14Z"
                    ),
                    "expires_utc": (
                        horizons["expires_utc"]
                        if horizons["status"] == "available"
                        else "2026-12-29T18:11:12Z"
                    ),
                    "content_sha256": "9c2192223043" + "0" * 52,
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
                "display_timezone": DISPLAY_TZ,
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
                "start_utc": "2026-12-23T00:00:00Z",
                "end_utc": "2026-12-23T03:00:00Z",
                "display_timezone": DISPLAY_TZ,
            },
            "decision_cutoff": {"cutoff_utc": "2026-12-22T20:00:00Z"},
            "constraints": {
                "setup_minutes": 15,
                "pack_up_minutes": 10,
                "cooldown_minutes": 0,
                "max_outbound_drive_seconds": 5400,
                "preferred_round_trip_drive_hours": 1,
                "return_deadline_utc": "2026-12-23T06:00:00Z",
                "darkness_preference": "astronomical",
                "min_horizon_clearance_deg": 0,
                "switch_hurdle": 0.15,
                "prices": {"drive": 0.08, "excess": 0, "wait": 0, "regret": 0},
                "legacy_sensitivity": {"strictness": 1, "goal_minutes": 20, "delay_weight": 0},
            },
        },
        "now_utc": "2026-12-22T20:00:00Z",
    }
    r_plan = client.post("/avalon/observing-plan/validate", json=plan_payload, headers=headers)
    _check(r_plan.status_code == 200, f"observing-plan/validate failed: {r_plan.status_code} {r_plan.text}")
    plan_data = r_plan.json()
    _check(plan_data["status"] == "valid", "Plan must validate cleanly")

    # 2. Site shortlist
    r_short = client.post(
        "/avalon/sites/shortlist",
        json={
            "decision_cutoff_utc": "2026-12-22T20:00:00Z",
            "visit": {
                "arrival_utc": "2026-12-23T00:45:00Z",
                "packup_end_utc": "2026-12-23T02:10:00Z",
            },
            "home": {"site_id": "home", "label": "Home (St. John's)"},
            "use_catalogue": False,
            "sites": [{"site_id": "whitbourne", "label": "Whitbourne", "kind": "public"}],
        },
        headers=headers,
    )
    _check(r_short.status_code == 200, f"sites/shortlist failed: {r_short.status_code} {r_short.text}")
    short_data = r_short.json()

    # 3. #738 local OSM/OSRM round-trip routing
    r_route = client.post(
        "/avalon/routes/round-trip",
        json={
            "decision_cutoff_utc": "2026-12-22T20:00:00Z",
            "origin_site_id": "st-johns",
            "departure_utc": "2026-12-22T23:30:00Z",
            "return_deadline_utc": "2026-12-23T06:00:00Z",
            "setup_seconds": 900,
            "packup_seconds": 600,
            "shortlist": short_data,
        },
        headers=headers,
    )
    _check(r_route.status_code == 200, f"routes/round-trip failed: {r_route.status_code} {r_route.text}")
    route_data = r_route.json()
    wb_leg = next(
        row for row in (route_data.get("routes") or route_data.get("candidates") or [])
        if row.get("site_id") == "whitbourne"
    )
    outbound = wb_leg["outbound"]
    ret_leg = wb_leg.get("return") or wb_leg["return_leg"]
    out_dur = outbound.get("duration_seconds") if outbound.get("duration_seconds") is not None else outbound["duration_s"]
    out_dist = outbound.get("distance_meters") if outbound.get("distance_meters") is not None else outbound["distance_m"]
    ret_dur = ret_leg.get("duration_seconds") if ret_leg.get("duration_seconds") is not None else ret_leg["duration_s"]
    ret_dist = ret_leg.get("distance_meters") if ret_leg.get("distance_meters") is not None else ret_leg["distance_m"]
    _check(abs(out_dur - 4179.7) < 0.2, f"Outbound OSRM duration mismatch: {out_dur}")
    _check(abs(ret_dur - 4112.2) < 0.2, f"Return OSRM duration mismatch: {ret_dur}")
    _check(outbound.get("geometry") is None, "#738 overview=false must keep geometry null (no straight line)")
    _check(outbound.get("straight_line_fallback_used") is not True, "Straight-line fallback forbidden")

    # 4. Viewing direction with retained Moon azimuth/elevation (no fabricated HRDEM horizon)
    sj_moon = (
        horizons["geometry_at_01z"]["moon"]["st-johns"]
        if horizons["status"] == "available"
        else {"azimuth_deg": 133.273, "altitude_deg": 63.506}
    )
    wb_moon = (
        horizons["geometry_at_01z"]["moon"]["whitbourne"]
        if horizons["status"] == "available"
        else {"azimuth_deg": 131.665, "altitude_deg": 63.177}
    )
    r_dir = client.post(
        "/avalon/sites/viewing-direction",
        json={
            "decision_cutoff_utc": "2026-12-22T20:00:00Z",
            "sites": [
                {
                    "site_id": "st-johns",
                    "target_azimuth_deg": sj_moon["azimuth_deg"],
                    "target_altitude_deg": sj_moon["altitude_deg"],
                    "target_id": "moon",
                    "valid_utc": M3_TARGET_UTC,
                    "access_status": "unknown",
                },
                {
                    "site_id": "whitbourne",
                    "target_azimuth_deg": wb_moon["azimuth_deg"],
                    "target_altitude_deg": wb_moon["altitude_deg"],
                    "target_id": "moon",
                    "valid_utc": M3_TARGET_UTC,
                    "access_status": "unknown",
                },
            ],
        },
        headers=headers,
    )
    _check(r_dir.status_code == 200, f"sites/viewing-direction failed: {r_dir.status_code} {r_dir.text}")
    dir_data = r_dir.json()

    # 5. Distant solar eclipse (2027-08-02) weather check schedule -> 0 downloads, next check in NST/NDT
    r_sched = client.post(
        "/avalon/weather/check-schedule",
        json={
            "event_id": DISTANT_ECLIPSE_ID,
            "event_class": "eclipse",
            "valid_start_utc": DISTANT_ECLIPSE_START_UTC,
            "valid_end_utc": DISTANT_ECLIPSE_END_UTC,
            "now_utc": DISTANT_ECLIPSE_CHECK_REF_UTC,
            "decision_cutoff_utc": DISTANT_ECLIPSE_CHECK_REF_UTC,
            "site_ids": list(PUBLIC_ANCHORS),
            "offline": True,
        },
        headers=headers,
    )
    _check(r_sched.status_code == 200, f"weather/check-schedule failed: {r_sched.status_code} {r_sched.text}")
    sched_data = r_sched.json()
    _check(sched_data.get("network_fetches", 0) == 0, "Distant eclipse schedule must trigger 0 weather fetches")

    # 6. Synthetic eclipse adapter sanity (distinguishes synthetic geometry from provider captures)
    eclipse_adapter = build_synthetic_eclipse_adapter()
    eclipse_records = eclipse_adapter.list_events() if hasattr(eclipse_adapter, "list_events") else []

    # 7. Honest live V4 decision (NO fabricated simulated winner — unknown access + unresolved optics -> abstain)
    r_v4 = client.post(
        "/avalon/v4/live-decision",
        json={
            "decision_cutoff_utc": "2026-12-22T20:00:00Z",
            "as_of_utc": "2026-12-22T20:00:00Z",
            "common_window": {
                "start_utc": "2026-12-23T01:00:00Z",
                "end_utc": "2026-12-23T02:00:00Z",
            },
            "home_policy_id": "home",
            "evidence_kind": "retained" if m3["status"] == "available" else "unknown",
            "plan_mode": "live_plan",
            "path_models": ["stationary", "advected", "advected-wide", "strips"],
            "prices": {"preferred_drive_hours": "1", "drive": "0.08", "excess": "0", "wait": "0", "regret": "0"},
            "switch_hurdle": "0.15",
            "options": [
                {
                    "policy_id": "home",
                    "site_id": "st-johns",
                    "kind": "stay",
                    "outbound_seconds": 0,
                    "return_seconds": 0,
                    "wait_seconds": 0,
                    "setup_seconds": 900,
                    "packup_seconds": 600,
                    "depart_utc": "2026-12-23T00:45:00Z",
                    "return_deadline_utc": "2026-12-23T06:00:00Z",
                    "access_status": "unknown",
                    "evidence_kind": "retained" if m3["status"] == "available" else "unknown",
                },
                {
                    "policy_id": "drive-whitbourne",
                    "site_id": "whitbourne",
                    "kind": "drive",
                    "outbound_seconds": round(out_dur),
                    "return_seconds": round(ret_dur),
                    "wait_seconds": 0,
                    "setup_seconds": 900,
                    "packup_seconds": 600,
                    "max_outbound_drive_seconds": 5400,
                    "depart_utc": "2026-12-22T23:30:00Z",
                    "return_deadline_utc": "2026-12-23T06:00:00Z",
                    "access_status": "unknown",
                    "evidence_kind": "retained" if m3["status"] == "available" else "unknown",
                },
            ],
        },
        headers=headers,
    )
    _check(r_v4.status_code == 200, f"v4/live-decision failed: {r_v4.status_code} {r_v4.text}")
    v4_data = r_v4.json()
    _check(v4_data.get("winner_site_id") is None, "Honest live V4 must abstain without verified access/optics")
    _check(v4_data.get("recommended_site_id") is None, "Honest live V4 must not recommend a site without access/optics")
    _check(v4_data.get("action") == "abstain", f"Expected abstain, got {v4_data.get('action')}")
    _check(v4_data.get("probability_claim_status") == "uncalibrated-withheld",
           "Probability claim status must be uncalibrated-withheld")
    _check(v4_data.get("demo_fallback_used") is False, "No silent demo fallback permitted")

    next_utc = sched_data.get("next_useful_check_utc")
    next_local = sched_data.get("next_useful_check_local")
    next_local_iso = (
        next_local.get("iso") if isinstance(next_local, dict) else next_local
    ) or (_to_st_johns(next_utc) if next_utc else None)
    return {
        "plan_status": plan_data["status"],
        "shortlist_summary": {
            "evidence_status": short_data.get("evidence_status"),
            "eligible": [s.get("site_id") for s in short_data.get("eligible", [])],
            "unresolved": [s.get("site_id") for s in short_data.get("unresolved", [])],
            "excluded": [s.get("site_id") for s in short_data.get("excluded", [])],
        },
        "osrm_routing": {
            "graph_status": route_data.get("graph_status"),
            "graph_source_edition": (route_data.get("graph_provenance") or {}).get("source_edition"),
            "outbound_duration_s": out_dur,
            "outbound_distance_m": out_dist,
            "return_duration_s": ret_dur,
            "return_distance_m": ret_dist,
            "geometry_status": outbound.get("geometry_status"),
            "straight_line_fallback_permitted": bool(route_data.get("straight_line_fallback_permitted")),
            "straight_line_fallback_used": bool(outbound.get("straight_line_fallback_used")),
        },
        "viewing_direction": {
            "schema_version": dir_data.get("schema_version"),
            "evidence_kind": dir_data.get("evidence_kind"),
            "sites_evaluated": [s.get("site_id") for s in dir_data.get("sites", [])],
            "silent_fallback_permitted": dir_data.get("silent_fallback_permitted"),
        },
        "distant_eclipse_schedule": {
            "event_id": DISTANT_ECLIPSE_ID,
            "event_start_utc": DISTANT_ECLIPSE_START_UTC,
            "state": sched_data.get("state"),
            "download_permitted": sched_data.get("download_permitted"),
            "invented_weather": sched_data.get("invented_weather"),
            "next_useful_check_utc": next_utc,
            "next_useful_check_st_johns": next_local_iso,
            "next_useful_check_provider": sched_data.get("next_useful_check_provider"),
            "network_fetches": sched_data.get("network_fetches", 0),
            "eclipse_adapter_events": len(eclipse_records),
        },
        "live_v4_decision": {
            "status": v4_data.get("status"),
            "action": v4_data.get("action"),
            "recommended_site_id": v4_data.get("recommended_site_id"),
            "winner_site_id": v4_data.get("winner_site_id"),
            "recommended_policy_id": v4_data.get("recommended_policy_id"),
            "probability_claim_status": v4_data.get("probability_claim_status"),
            "demo_fallback_used": v4_data.get("demo_fallback_used"),
            "silent_fallback_permitted": v4_data.get("silent_fallback_permitted"),
        },
    }


def _verify_negative_guards(client: Any) -> dict[str, Any]:
    """Verify negative ADR 0001/0002, CORS, privacy, and malformed-input guards."""
    headers = {"content-type": "application/json"}
    encoded = json.dumps(default_settings()).encode()

    checks = {
        "duplicate_key_400": client.post(
            "/avalon/trip-v4", content=b'{"version":1,"version":1}', headers=headers
        ).status_code == 400,
        "private_coord_400": client.post(
            "/avalon/trip-v4", content=b'{"version":1,"latitude":47.56}', headers=headers
        ).status_code == 400,
        "cross_origin_403": client.post(
            "/avalon/trip-v4",
            content=encoded,
            headers=headers | {"origin": "https://example.invalid"},
        ).status_code == 403,
        "oversized_413": client.post(
            "/avalon/trip-v4", content=b"x" * 2050, headers=headers
        ).status_code == 413,
        "live_decision_private_coord_400": client.post(
            "/avalon/v4/live-decision",
            json={"decision_cutoff_utc": NEGATIVE_CUTOFF_UTC, "latitude": 47.56},
            headers=headers,
        ).status_code == 400,
    }
    sim_resp = client.post(
        "/avalon/v4/live-decision",
        json={
            "decision_cutoff_utc": NEGATIVE_CUTOFF_UTC,
            "as_of_utc": NEGATIVE_CUTOFF_UTC,
            "common_window": {"start_utc": "2026-12-23T22:00:00Z", "end_utc": "2026-12-23T23:00:00Z"},
            "home_policy_id": "home",
            "evidence_kind": "simulation",
            "plan_mode": "live_plan",
            "path_models": ["stationary"],
            "options": [
                {
                    "policy_id": "home",
                    "site_id": "st-johns",
                    "kind": "stay",
                    "outbound_seconds": 0,
                    "return_seconds": 0,
                    "wait_seconds": 0,
                    "setup_seconds": 60,
                    "packup_seconds": 60,
                    "depart_utc": "2026-12-23T22:00:00Z",
                    "return_deadline_utc": "2026-12-24T01:00:00Z",
                    "access_status": "verified_open",
                    "evidence_kind": "simulation",
                },
                {
                    "policy_id": "drive",
                    "site_id": "whitbourne",
                    "kind": "drive",
                    "outbound_seconds": 1800,
                    "return_seconds": 1800,
                    "wait_seconds": 0,
                    "setup_seconds": 60,
                    "packup_seconds": 60,
                    "depart_utc": "2026-12-23T21:25:00Z",
                    "return_deadline_utc": "2026-12-24T01:00:00Z",
                    "access_status": "verified_open",
                    "evidence_kind": "simulation",
                },
            ],
            "hypotheses": {
                "stationary": {
                    "member_weights": {"m1": "1"},
                    "worlds": [{"member": "m1", "draw": "clear", "weight": "1", "outcomes": {"home": "0", "drive": "1"}}],
                },
            },
        },
        headers=headers,
    )
    sim_body = sim_resp.json() if sim_resp.status_code == 200 else {}
    sim_blocked = (
        sim_resp.status_code == 200
        and sim_body.get("status") == "unavailable"
        and sim_body.get("action") == "abstain"
        and sim_body.get("winner_site_id") is None
        and sim_body.get("recommended_site_id") is None
        and sim_body.get("has_simulation") is True
        and sim_body.get("demo_fallback_used") is False
    )
    checks["live_decision_simulation_winner_suppressed_in_live_mode"] = sim_blocked
    _check(all(checks.values()), f"Negative guard check failed: {checks}")
    return checks


def run_verification(*, require_retained: bool = False) -> dict[str, Any]:
    """Run the full offline M6.7.1 verification suite under local_guard()."""
    from fastapi.testclient import TestClient

    with local_guard() as (stores, blocked):
        from poc.map.server.app import create_app

        m3 = _load_m3_hrdps_trace()
        m4 = _load_m4_hrdps_18z_trace()
        horizons = _load_horizons_sun_moon_trace()
        wn3 = _load_wn3_windows_trace()
        aurora = _verify_expired_aurora_trace()

        if require_retained:
            for label, section in (("M3 HRDPS", m3), ("M4 HRDPS 18Z", m4), ("Horizons", horizons), ("WN3", wn3)):
                _check(section["status"] == "available", f"Required retained input missing: {label}")
            _check(aurora["status"] == "suppressed_expired", "Required retained OVATION missing")

        app = create_app()
        with TestClient(app) as client:
            pipeline = _verify_live_m6_pipeline(client, horizons=horizons, m3=m3)
            negatives = _verify_negative_guards(client)
            r_751 = client.post(
                "/avalon/trip-v4",
                content=json.dumps(default_settings()).encode(),
                headers={"content-type": "application/json"},
            )
            _check(r_751.status_code == 200, "Pinned #751 trip-v4 replay failed")
            pinned_751 = r_751.json()["retained"]
            pinned_summary = (
                retained_parity(pinned_751)
                if require_retained or pinned_751["status"] == "available"
                else {"status": "unavailable"}
            )

    # Explicit release-gate honesty summary (ADR 0002)
    actionable_comparison = (
        {
            "status": "available",
            "evidence_kind": "retained",
            "valid_utc": M3_TARGET_UTC,
            "valid_st_johns": _to_st_johns(M3_TARGET_UTC),
            "hrdps_00z_cloud_pct": m3["target_cloud_pct"],
            "hrdps_00z_diff_pp": m3["whitbourne_minus_st_johns_pp"],
            "hrdps_18z_diff_pp_at_01z": m4["readings"]["2026-12-23T01:00:00Z"]["whitbourne_minus_st_johns_pp"]
            if m4["status"] == "available" else None,
            "wn3_overlap_paired_members": wn3["windows"]["overlap_01z_02z_leads_7_8"]["paired_complete_members"]
            if wn3["status"] == "available" else None,
            "wn3_overlap_mean_tcc_pct": wn3["windows"]["overlap_01z_02z_leads_7_8"]["first_hour_mean_tcc_pct"]
            if wn3["status"] == "available" else None,
            "moon_st_johns_az_el": horizons["geometry_at_01z"]["moon"]["st-johns"]
            if horizons["status"] == "available" else None,
            "osrm_outbound_s": pipeline["osrm_routing"]["outbound_duration_s"],
            "osrm_return_s": pipeline["osrm_routing"]["return_duration_s"],
            "automated_drive_winner": False,
            "honest_abstain_reason": [
                "public_site_night_access_unknown",
                "continuous_hrdem_horizon_unavailable",
                "directional_optics_unresolved",
            ],
            "simulated_winner_substituted": False,
        }
        if m3["status"] == "available"
        else {"status": "unavailable", "reason": "m3_store_absent", "simulated_winner_substituted": False}
    )

    return {
        "issue": 849,
        "schema": "avalon-m6-trip-verification/v1",
        "retained_inputs": {
            "m3_hrdps_00z": m3,
            "m4_hrdps_18z": m4,
            "jpl_horizons_sun_moon": horizons,
            "m5_wn3_64_members": wn3,
            "noaa_swpc_ovation_expired": aurora,
        },
        "actionable_provider_comparison": actionable_comparison,
        "live_m6_pipeline": pipeline,
        "pinned_751_comparison": pinned_summary,
        "negative_guards": negatives,
        "release_honesty": {
            "simulated_winner_satisfies_release": False,
            "probability_claim_status": "uncalibrated-withheld",
            "silent_fallback_permitted": False,
            "open_release_gates": [
                "verified_public_site_night_access",
                "continuous_hrdem_horizon_profile",
                "local_osrm_full_polyline_for_public_endpoints",
                "directional_event_optics_and_motion_evidence",
                "field_calibration_optional_research_per_adr0002",
            ],
        },
        "immutable_stores_checked": sum(value is not None for value in stores.values()),
        "blocked_network_attempts": sum(blocked.values()),
        "provider_requests": 0,
        "provider_bytes": 0,
        "peak_rss_bytes": peak_rss_bytes(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-retained", action="store_true")
    args = parser.parse_args()
    result = run_verification(require_retained=args.require_retained)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
