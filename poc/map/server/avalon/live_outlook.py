"""End-to-end read-only 2-week V4 live outlook runner for Avalon (#895).

Chains the full M6 pipeline strictly read-only (`?mode=ro&immutable=1`, zero
outbound network calls, zero mutation of local state):

1. Queries ``default_event_index()`` over the requested UTC window (default:
   next 14 days from ``now_utc``), separating real events
   (``evidence_kind != "simulation"``) from tagged simulation fixtures
   (disclosed by count, excluded from live outlook by default).
2. Evaluates CGVD2013 directional terrain horizons via
   ``retained_horizons.evaluate_retained_sites_viewing_direction(...)`` for
   ``st-johns`` (home, ``verified_open``) and ``whitbourne`` (public, default
   ``access_status="unknown"`` / ``access_disposition="unresolved"`` unless
   ``--assume-whitbourne-open`` is explicitly requested).
3. Auto-detects the latest full retained WeatherNext 3 run/revision in
   ``m5-wn3.sqlite`` (strictly ``?mode=ro&immutable=1``) and, for each real
   event overlapping WN3 coverage, runs:
   ``build_scenarios_from_retained_wn3(..., cloud_reconciliation="envelope")``
   -> ``resolve_event_success_payload(...)``
   -> ``resolve_live_decision_payload(...)``.
4. Computes BOTH:
   - ``strict_live_decision``: using Whitbourne's real ``access_status="unknown"``
     (ADR 0002 honesty; or ``verified_open`` only when explicitly requested via
     ``--assume-whitbourne-open``), AND
   - ``weather_horizon_comparison``: V4's exact ``drive`` vs ``home`` utility
     margin, ``action``, ``winner_site_id``, and per-site ``pass``/``fail``/
     ``unknown`` masses when both sites are treated as open (explicitly labeled
     ``conditional_on_site_access: true`` and
     ``probability_claim_status: "uncalibrated-withheld"``).

Displays all times in ``America/St_Johns`` (NST/NDT) while joining strictly on
UTC. Never emits private coordinates, raw payload bytes, or local filesystem
paths.
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
from typing import Any, Literal

from .event_index import EventQuery, default_event_index
from .observing_plan import (
    DISPLAY_TIMEZONE,
    PLAN_SCHEMA_VERSION,
    _format_utc,
    build_observing_plan,
    parse_rfc3339_instant,
    to_st_johns_display,
)
from .retained_horizons import evaluate_retained_sites_viewing_direction
from .v4_event_success import OBSERVING_MODES, resolve_event_success_payload
from .v4_live_adapter import build_live_v4_request
from .v4_live_decision import resolve_live_decision_payload
from .v4_live_scenarios import build_scenarios_from_retained_wn3
from .wn3_refresh import (
    RETAINED_RIGHTS,
    RETAINED_SCHEMA_USER_VERSION,
    CandidateSite,
)


OUTLOOK_SCHEMA_VERSION = "avalon-live-outlook/v1"
PROBABILITY_CLAIM_STATUS = "uncalibrated-withheld"
PUBLIC_ANCHORS: tuple[str, str] = ("st-johns", "whitbourne")
DEFAULT_WN3_DB_PATH = Path.home() / ".local" / "state" / "advancedWeather" / "m5-wn3.sqlite"

# Verified #738 local OSM/OSRM St. John's <-> Whitbourne round-trip baseline.
OSRM_WHITBOURNE_OUTBOUND_S = 4180
OSRM_WHITBOURNE_RETURN_S = 4112
DEFAULT_SETUP_S = 900
DEFAULT_PACKUP_S = 600
DEFAULT_MAX_OUTBOUND_S = 5400
DEFAULT_PRICES: dict[str, str] = {
    "preferred_drive_hours": "1",
    "drive": "0.08",
    "excess": "0",
    "wait": "0",
    "regret": "0",
}
DEFAULT_SWITCH_HURDLE = "0.15"

_EVENT_CLASS_TO_PLAN_CLASS: dict[str, str] = {
    "planets": "planet",
    "moon_dark_sky": "field",
    "eclipse": "eclipse",
    "meteor_shower": "radiant",
    "deep_sky": "field",
    "custom": "custom",
    "comet": "comet",
    "occultation": "occultation",
    "satellite_pass": "illuminated-pass",
    "aurora": "aurora",
}
_PLAN_METHOD_BY_MODE: dict[str, str] = {
    "visual": "visual",
    "continuous_recording": "camera",
    "scheduled_exposure": "camera",
    "telescope": "telescope",
}
_FULL_LEADS = list(range(1, 361))
_HOUR = timedelta(hours=1)


def _norm_utc_str(raw: str | datetime) -> str:
    if isinstance(raw, datetime):
        dt = raw.astimezone(timezone.utc) if raw.tzinfo else raw.replace(tzinfo=timezone.utc)
        return _format_utc(dt)
    return _format_utc(parse_rfc3339_instant(raw.strip(), "timestamp"))


def _parse_dt(raw: str) -> datetime:
    return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(timezone.utc)


def _inspect_latest_wn3_pin(
    wn3_db_path: Path,
    *,
    now_dt: datetime,
) -> tuple[dict[str, Any] | None, tuple[CandidateSite, ...], str | None]:
    """Detect the latest unexpired retained WN3 snapshot strictly read-only.

    Opens ``wn3_db_path`` with ``?mode=ro&immutable=1`` and never returns the
    database path or filename.
    """
    try:
        resolved = wn3_db_path.expanduser().resolve()
        if not resolved.is_file():
            return None, (), "wn3_store_unavailable"
        uri = f"{resolved.as_uri()}?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            uv = db.execute("PRAGMA user_version").fetchone()
            if uv != (RETAINED_SCHEMA_USER_VERSION,):
                return None, (), "wn3_schema_unsupported"
            rows = db.execute(
                "SELECT run, revision, metadata FROM snapshots ORDER BY run DESC, revision DESC"
            ).fetchall()
            candidates: list[tuple[tuple[int, datetime, datetime, str], dict[str, Any], tuple[CandidateSite, ...]]] = []
            for run_raw, revision, meta_raw in rows:
                try:
                    meta = json.loads(meta_raw)
                except (TypeError, ValueError):
                    continue
                if not isinstance(meta, Mapping):
                    continue
                if meta.get("rights") != RETAINED_RIGHTS:
                    continue
                try:
                    expires_dt = _parse_dt(str(meta["expires"]))
                    run_dt = _parse_dt(str(run_raw))
                except (KeyError, ValueError):
                    continue
                if expires_dt <= now_dt:
                    continue
                avail_leads = meta.get("available_leads") or []
                is_full = int(avail_leads == _FULL_LEADS)
                if not avail_leads:
                    continue
                receipt_row = db.execute(
                    "SELECT MAX(bands.receipt) FROM snapshot_bands "
                    "JOIN bands ON bands.id = snapshot_bands.band "
                    "WHERE snapshot_bands.revision = ?",
                    (revision,),
                ).fetchone()
                receipt_raw = receipt_row[0] if receipt_row else None
                if not receipt_raw:
                    continue
                try:
                    receipt_dt = _parse_dt(str(receipt_raw))
                except ValueError:
                    continue
                cells_raw = meta.get("cells") or []
                try:
                    sites = tuple(CandidateSite(str(c["alias"]), int(c["id"])) for c in cells_raw)
                except Exception:
                    continue
                if not sites:
                    continue
                min_lead = int(min(avail_leads))
                max_lead = int(max(avail_leads))
                pin = {
                    "status": "available",
                    "evidence_kind": "retained",
                    "provider": "Google WeatherNext 3 (64 native members)",
                    "run_utc": _format_utc(run_dt),
                    "run_local": to_st_johns_display(_format_utc(run_dt)),
                    "receipt_utc": _format_utc(receipt_dt),
                    "receipt_local": to_st_johns_display(_format_utc(receipt_dt)),
                    "expires_utc": _format_utc(expires_dt),
                    "revision": str(revision),
                    "revision_prefix": str(revision)[:12],
                    "full_360_leads": bool(is_full),
                    "available_lead_count": len(avail_leads),
                    "valid_start_utc": _format_utc(run_dt + timedelta(hours=min_lead)),
                    "valid_end_utc": _format_utc(run_dt + timedelta(hours=max_lead)),
                    "valid_start_local": to_st_johns_display(_format_utc(run_dt + timedelta(hours=min_lead))),
                    "valid_end_local": to_st_johns_display(_format_utc(run_dt + timedelta(hours=max_lead))),
                    "sites": [s.site_id for s in sites],
                }
                candidates.append(((is_full, run_dt, receipt_dt, str(revision)), pin, sites))
    except (OSError, sqlite3.Error, ValueError):
        return None, (), "wn3_read_error"

    if not candidates:
        return None, (), "wn3_no_unexpired_snapshot"
    candidates.sort(key=lambda item: item[0], reverse=True)
    _key, best_pin, best_sites = candidates[0]
    return best_pin, best_sites, None


def _build_event_live_request(
    event: Mapping[str, Any],
    *,
    win_start_utc: str,
    win_end_utc: str,
    cutoff_utc: str,
    mode: str,
    wn3_pin: Mapping[str, Any],
) -> dict[str, Any]:
    ev_id = str(event["event_id"])
    ev_cat = str(event["category"])
    plan_class = _EVENT_CLASS_TO_PLAN_CLASS.get(ev_cat, "custom")
    ev_kind = str(event["evidence_kind"])
    rec_utc = event.get("received_utc") or wn3_pin["receipt_utc"]
    exp_utc = event.get("expires_utc") or wn3_pin["expires_utc"]
    # Ensure observing-plan interval expires after now_utc while respecting real provenance.
    sha = event.get("content_sha256") or hashlib.sha256(
        f"{ev_id}:{event.get('revision', '')}".encode("utf-8")
    ).hexdigest()
    win_end_dt = _parse_dt(win_end_utc)
    return_deadline_utc = _format_utc(win_end_dt + timedelta(hours=6))
    timing_mode = "scheduled" if mode == "scheduled_exposure" else "continuous"
    raw_plan = {
        "schema_version": PLAN_SCHEMA_VERSION,
        "plan_id": f"outlook-{ev_id}"[:128],
        "plan_kind": "live",
        "replay_ref": None,
        "event": {
            "event_id": ev_id,
            "event_class": plan_class,
            "target_id": str(event.get("target_id") or ev_cat),
            "evidence_kind": ev_kind if ev_kind in ("provider", "retained", "simulation", "unknown") else "unknown",
            "provider": {
                "source_id": str(event.get("provider_id") or "local-index"),
                "edition": str(event.get("provider_edition") or "local"),
                "release_utc": event.get("release_utc"),
                "receipt_utc": str(rec_utc),
                "expires_utc": str(exp_utc),
                "content_sha256": sha,
            },
        },
        "observer": {
            "origin_ref": {
                "kind": "public-site",
                "id": "st-johns",
                "label": "St. John's",
                "private_coordinates_redacted": True,
            },
            "candidate_site_ids": list(PUBLIC_ANCHORS),
            "map_pin_ref": None,
            "display_timezone": DISPLAY_TIMEZONE,
        },
        "observing_mode": {
            "method": _PLAN_METHOD_BY_MODE.get(mode, "visual"),
            "timing_mode": timing_mode,
            "minimum_continuous_seconds": 600,
            "scheduled_exposure_seconds": 600 if timing_mode == "scheduled" else None,
            "band": "visible",
            "path_models": ["stationary"],
        },
        "interval": {
            "start_utc": win_start_utc,
            "end_utc": win_end_utc,
            "display_timezone": DISPLAY_TIMEZONE,
        },
        "decision_cutoff": {"cutoff_utc": cutoff_utc},
        "constraints": {
            "setup_minutes": DEFAULT_SETUP_S // 60,
            "pack_up_minutes": DEFAULT_PACKUP_S // 60,
            "cooldown_minutes": 0,
            "max_outbound_drive_seconds": DEFAULT_MAX_OUTBOUND_S,
            "preferred_round_trip_drive_hours": 1,
            "return_deadline_utc": return_deadline_utc,
            "darkness_preference": "astronomical",
            "min_horizon_clearance_deg": 0,
            "switch_hurdle": float(DEFAULT_SWITCH_HURDLE),
            "prices": {"drive": float(DEFAULT_PRICES["drive"]), "excess": 0, "wait": 0, "regret": 0},
            "legacy_sensitivity": {"strictness": 1, "goal_minutes": 20, "delay_weight": 0},
        },
        "evidence_state": {
            "silent_fallback_permitted": False,
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        },
    }
    plan = build_observing_plan(raw_plan, now_utc=cutoff_utc)
    return build_live_v4_request(plan, now_utc=cutoff_utc)


def _normalize_v4_viewing_status(overall: str) -> str:
    """Map site_viewing_direction overall_status to v4_live_decision's valid enum."""
    if overall in ("clear", "partial_clear", "partial"):
        return "clear"
    if overall in ("obstructed", "partial_obstructed"):
        return "obstructed"
    return "unknown"


def _build_event_visibility_for_v4(
    event: Mapping[str, Any],
    vd_by_site: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    ev_cat = str(event["category"])
    ev_id = str(event["event_id"])
    ev_kind = str(event["evidence_kind"])
    meta = event.get("metadata") if isinstance(event.get("metadata"), Mapping) else {}
    meta_sites = meta.get("sites") if isinstance(meta.get("sites"), Mapping) else {}

    sites_out: dict[str, dict[str, Any]] = {}
    for sid in PUBLIC_ANCHORS:
        vd_site = vd_by_site.get(sid) or {}
        overall = str(vd_site.get("overall_status", "unknown"))
        clear_segs = [
            {
                "start_utc": seg["start_utc"],
                "end_utc": seg["end_utc"],
                "visible": True,
                "status": "visible",
            }
            for seg in (vd_site.get("segments") or ())
            if seg.get("status") == "clear" and seg.get("end_utc", "") > seg.get("start_utc", "")
        ]
        missing = list(vd_site.get("missing_reasons") or ())
        if overall == "clear" and clear_segs:
            site_status = "available"
        elif overall in ("obstructed", "partial_obstructed"):
            site_status = "unavailable"
            if "viewing_direction_obstructed" not in missing:
                missing.append("viewing_direction_obstructed")
        elif overall in ("partial", "partial_clear") and clear_segs:
            site_status = "partial"
        else:
            site_status = "unknown"
            if not missing:
                missing.append("viewing_direction_unknown")

        site_rec: dict[str, Any] = {
            "status": site_status,
            "intervals": clear_segs,
            "missing_reasons": missing,
        }
        if ev_cat == "aurora":
            aur_site = meta_sites.get(sid) if isinstance(meta_sites.get(sid), Mapping) else {}
            north = aur_site.get("northern_sky_52_57n") if isinstance(aur_site.get("northern_sky_52_57n"), Mapping) else {}
            overhead = aur_site.get("overhead") if isinstance(aur_site.get("overhead"), Mapping) else {}
            reading = north if north.get("ovation_probability_pct") is not None else overhead
            site_rec["ovation_probability_pct"] = reading.get("ovation_probability_pct")
            site_rec["value_status"] = str(reading.get("value_status") or "missing")
            if meta.get("forecast_target_utc"):
                site_rec["forecast_target_utc"] = meta["forecast_target_utc"]
        sites_out[sid] = site_rec

    return {
        "event_id": ev_id,
        "event_class": ev_cat,
        "evidence_kind": ev_kind,
        "received_utc": event.get("received_utc"),
        "expires_utc": event.get("expires_utc"),
        "sites": sites_out,
    }


def _build_decision_options(
    *,
    vd_by_site: Mapping[str, Mapping[str, Any]],
    whitbourne_access: str,
    cutoff_dt: datetime,
    win_start_dt: datetime,
    win_end_dt: datetime,
    evidence_kind: str,
) -> list[dict[str, Any]]:
    home_depart_dt = max(cutoff_dt, win_start_dt - timedelta(seconds=DEFAULT_SETUP_S))
    wb_depart_dt = max(cutoff_dt, win_start_dt - timedelta(seconds=OSRM_WHITBOURNE_OUTBOUND_S + DEFAULT_SETUP_S))
    deadline_utc = _format_utc(win_end_dt + timedelta(hours=6))
    home_vd = _normalize_v4_viewing_status(str((vd_by_site.get("st-johns") or {}).get("overall_status", "unknown")))
    wb_vd = _normalize_v4_viewing_status(str((vd_by_site.get("whitbourne") or {}).get("overall_status", "unknown")))
    wb_disp = {
        "verified_open": "eligible",
        "closed": "excluded",
        "unknown": "unresolved",
    }[whitbourne_access]
    return [
        {
            "policy_id": "home",
            "site_id": "st-johns",
            "kind": "stay",
            "outbound_seconds": 0,
            "return_seconds": 0,
            "wait_seconds": 0,
            "setup_seconds": DEFAULT_SETUP_S,
            "packup_seconds": DEFAULT_PACKUP_S,
            "depart_utc": _format_utc(home_depart_dt),
            "return_deadline_utc": deadline_utc,
            "access_status": "verified_open",
            "site_disposition": "eligible",
            "viewing_direction_status": home_vd,
            "evidence_kind": evidence_kind,
        },
        {
            "policy_id": "drive-whitbourne",
            "site_id": "whitbourne",
            "kind": "drive",
            "outbound_seconds": OSRM_WHITBOURNE_OUTBOUND_S,
            "return_seconds": OSRM_WHITBOURNE_RETURN_S,
            "wait_seconds": 0,
            "setup_seconds": DEFAULT_SETUP_S,
            "packup_seconds": DEFAULT_PACKUP_S,
            "max_outbound_drive_seconds": DEFAULT_MAX_OUTBOUND_S,
            "depart_utc": _format_utc(wb_depart_dt),
            "return_deadline_utc": deadline_utc,
            "access_status": whitbourne_access,
            "site_disposition": wb_disp,
            "viewing_direction_status": wb_vd,
            "evidence_kind": evidence_kind,
        },
    ]


def _summarize_decision(
    decision: Mapping[str, Any],
    *,
    conditional_on_site_access: bool,
    whitbourne_access_assumed: str,
) -> dict[str, Any]:
    ranked = decision.get("ranked_alternatives") or []
    drive_row = next((r for r in ranked if r.get("policy_id") == "drive-whitbourne"), None)
    return {
        "decision_id": decision.get("decision_id"),
        "status": decision.get("status"),
        "action": decision.get("action"),
        "winner_site_id": decision.get("winner_site_id"),
        "recommended_policy_id": decision.get("recommended_policy_id"),
        "conditional_leader": decision.get("conditional_leader"),
        "clears_switch_hurdle": decision.get("clears_switch_hurdle"),
        "switch_hurdle": decision.get("switch_hurdle"),
        "limiting_rival": decision.get("limiting_rival"),
        "drive_vs_home_utility_margin": drive_row.get("vs_home_utility") if drive_row else decision.get("margin_range"),
        "drive_vs_home_adjusted_lower": drive_row.get("vs_home_adjusted_lower") if drive_row else None,
        "margin_range": decision.get("margin_range"),
        "pivotal_uncertainty": decision.get("pivotal_uncertainty"),
        "reasons": list(decision.get("reasons") or ()),
        "conditional_on_site_access": conditional_on_site_access,
        "whitbourne_access_status": whitbourne_access_assumed,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
    }


def _summarize_site_masses(
    event_success: Mapping[str, Any],
    *,
    mode: str,
) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    sites = event_success.get("sites") or {}
    for sid in PUBLIC_ANCHORS:
        s_row = sites.get(sid) or {}
        m_row = (s_row.get("modes") or {}).get(mode) or {}
        mass = m_row.get("mass") or {}
        counts = m_row.get("counts") or {}
        bounds = m_row.get("score_bounds") or {}
        out[sid] = {
            "status": m_row.get("status", "unknown"),
            "pass_mass": (mass.get("pass") or {}).get("value"),
            "pass_exact": (mass.get("pass") or {}).get("exact"),
            "fail_mass": (mass.get("fail") or {}).get("value"),
            "fail_exact": (mass.get("fail") or {}).get("exact"),
            "unknown_mass": (mass.get("unknown") or {}).get("value"),
            "unknown_exact": (mass.get("unknown") or {}).get("exact"),
            "counts": {
                "pass": counts.get("pass", 0),
                "fail": counts.get("fail", 0),
                "unknown": counts.get("unknown", 0),
                "total": counts.get("total", 0),
            },
            "score_bounds": [bounds.get("lower"), bounds.get("upper")] if bounds else None,
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        }
    return out


def _evaluate_horizon_pair(
    event: Mapping[str, Any],
    *,
    cutoff_utc: str,
    m4_cache_path: str | Path | Literal[False] | None,
    whitbourne_access: str,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    site_vis = event.get("site_visibility") or {}
    ev_start_utc = str(event["valid_start_utc"])
    ev_end_utc = str(event["valid_end_utc"])
    meta = event.get("metadata") if isinstance(event.get("metadata"), Mapping) else {}
    single_expanded = bool(meta.get("single_sample_cadence_expanded"))
    tracks_by_site: dict[str, list[dict[str, Any]]] = {}
    for sid in PUBLIC_ANCHORS:
        pts = [
            {
                "utc": b["valid_utc"],
                "azimuth_deg": b["azimuth_deg"],
                "altitude_deg": b["altitude_deg"],
            }
            for b in ((site_vis.get(sid) or {}).get("bearings") or ())
        ]
        # For a single-sample cadence bin expanded to [ev_start_utc, ev_end_utc],
        # hold the observed bearing across both endpoints so terrain horizon
        # evaluation emits a non-zero segment instead of a missing_track gap.
        if len(pts) == 1 and ev_end_utc > ev_start_utc and single_expanded:
            b0 = pts[0]
            pts = [
                {"utc": ev_start_utc, "azimuth_deg": b0["azimuth_deg"], "altitude_deg": b0["altitude_deg"]},
                {"utc": ev_end_utc, "azimuth_deg": b0["azimuth_deg"], "altitude_deg": b0["altitude_deg"]},
            ]
        tracks_by_site[sid] = pts
    wb_disp = {
        "verified_open": "eligible",
        "closed": "excluded",
        "unknown": "unresolved",
    }[whitbourne_access]
    return evaluate_retained_sites_viewing_direction(
        PUBLIC_ANCHORS,
        decision_cutoff_utc=cutoff_utc,
        as_of_utc=cutoff_utc,
        tracks_by_site=tracks_by_site,
        cache_path=m4_cache_path,
        event_id=str(event["event_id"]),
        target=str(event.get("target_id") or event["category"]),
        event_interval={
            "start_utc": str(event["valid_start_utc"]),
            "end_utc": str(event["valid_end_utc"]),
        },
        access_by_site={
            "st-johns": {"access_status": "verified_open", "access_disposition": "eligible"},
            "whitbourne": {"access_status": whitbourne_access, "access_disposition": wb_disp},
        },
    )


def _intersect_wn3_hours(
    ev_start_dt: datetime,
    ev_end_dt: datetime,
    wn3_start_dt: datetime,
    wn3_end_dt: datetime,
) -> tuple[datetime, datetime] | None:
    ov_start = max(ev_start_dt, wn3_start_dt)
    ov_end = min(ev_end_dt, wn3_end_dt)
    if ov_end < ov_start:
        return None
    req_start = max(wn3_start_dt, ov_start.replace(minute=0, second=0, microsecond=0))
    req_end = min(wn3_end_dt, ov_end.replace(minute=0, second=0, microsecond=0))
    if req_end < req_start:
        return None
    return req_start, req_end


def run_live_outlook(
    *,
    days: int = 14,
    mode: str = "visual",
    assume_whitbourne_open: bool = False,
    now_utc: str | datetime | None = None,
    ephemeris_dir: str | Path | None = None,
    m4_cache_path: str | Path | Literal[False] | None = None,
    wn3_db_path: str | Path | None = None,
    include_simulations: bool = False,
) -> dict[str, Any]:
    """Run the full read-only M6 2-week live outlook pipeline."""
    if type(days) is not int or days < 1 or days > 90:
        raise ValueError("days must be an integer in [1, 90].")
    if mode not in OBSERVING_MODES:
        raise ValueError(f"mode must be one of {OBSERVING_MODES}.")

    now_str = (
        _norm_utc_str(now_utc)
        if now_utc is not None
        else _format_utc(datetime.now(timezone.utc).replace(microsecond=0))
    )
    now_dt = _parse_dt(now_str)
    end_dt = now_dt + timedelta(days=days)
    end_str = _format_utc(end_dt)

    # Stage 1: EventIndex query (zero network).
    index = default_event_index(ephemeris_dir=ephemeris_dir)
    ev_resp = index.query(
        EventQuery(
            start_utc=now_str,
            end_utc=end_str,
            decision_cutoff_utc=now_str,
            as_of_utc=now_str,
            site_ids=PUBLIC_ANCHORS,
        )
    )
    all_events = list(ev_resp.get("events") or ())
    sim_events = [e for e in all_events if e.get("evidence_kind") == "simulation"]
    real_events = [e for e in all_events if e.get("evidence_kind") != "simulation"]
    selected_events = all_events if include_simulations else real_events

    # Stage 3 pre-step: Auto-detect latest full retained WN3 snapshot (read-only immutable).
    resolved_wn3_path = Path(wn3_db_path) if wn3_db_path is not None else DEFAULT_WN3_DB_PATH
    wn3_pin, wn3_sites, wn3_gap_reason = _inspect_latest_wn3_pin(resolved_wn3_path, now_dt=now_dt)
    wn3_start_dt = _parse_dt(wn3_pin["valid_start_utc"]) if wn3_pin else None
    wn3_end_dt = _parse_dt(wn3_pin["valid_end_utc"]) if wn3_pin else None

    strict_wb_access = "verified_open" if assume_whitbourne_open else "unknown"
    outlook_events: list[dict[str, Any]] = []

    for event in selected_events:
        ev_start_dt = _parse_dt(str(event["valid_start_utc"]))
        ev_end_dt = _parse_dt(str(event["valid_end_utc"]))
        ev_kind = str(event["evidence_kind"])

        # Stage 2: Retained CGVD2013 terrain horizon evaluation (both strict & open views).
        vd_strict, horizon_diags = _evaluate_horizon_pair(
            event,
            cutoff_utc=now_str,
            m4_cache_path=m4_cache_path,
            whitbourne_access=strict_wb_access,
        )
        vd_strict_by_site = {s["site_id"]: s for s in vd_strict["sites"]}
        if strict_wb_access == "verified_open":
            vd_open = vd_strict
            vd_open_by_site = vd_strict_by_site
        else:
            vd_open, _open_diags = _evaluate_horizon_pair(
                event,
                cutoff_utc=now_str,
                m4_cache_path=m4_cache_path,
                whitbourne_access="verified_open",
            )
            vd_open_by_site = {s["site_id"]: s for s in vd_open["sites"]}

        horizon_summary = {
            sid: {
                "overall_status": vd_strict_by_site[sid]["overall_status"],
                "access_status": vd_strict_by_site[sid]["access_status"],
                "terrain_status": (horizon_diags.get(sid) or {}).get("status", "unavailable"),
                "covered_sector_count": (horizon_diags.get(sid) or {}).get("covered_sector_count", 0),
                "sector_count": (horizon_diags.get(sid) or {}).get("sector_count", 0),
                "horizon_min_deg": (horizon_diags.get(sid) or {}).get("horizon_min_deg"),
                "horizon_max_deg": (horizon_diags.get(sid) or {}).get("horizon_max_deg"),
            }
            for sid in PUBLIC_ANCHORS
        }

        wn3_hours = (
            _intersect_wn3_hours(ev_start_dt, ev_end_dt, wn3_start_dt, wn3_end_dt)
            if (wn3_pin is not None and wn3_start_dt is not None and wn3_end_dt is not None)
            else None
        )

        entry: dict[str, Any] = {
            "event_id": str(event["event_id"]),
            "title": str(event["title"]),
            "category": str(event["category"]),
            "target_id": event.get("target_id"),
            "evidence_kind": ev_kind,
            "provider_id": str(event["provider_id"]),
            "valid_start_utc": str(event["valid_start_utc"]),
            "valid_end_utc": str(event["valid_end_utc"]),
            "valid_start_local": to_st_johns_display(str(event["valid_start_utc"])),
            "valid_end_local": to_st_johns_display(str(event["valid_end_utc"])),
            "crosses_local_midnight": bool(event.get("crosses_local_midnight")),
            "horizon": horizon_summary,
            "wn3_overlap": wn3_hours is not None,
            "wn3_window": None,
            "strict_live_decision": None,
            "weather_horizon_comparison": None,
            "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        }

        if wn3_hours is None or wn3_pin is None:
            entry["wn3_gap_reason"] = wn3_gap_reason or "event_outside_wn3_coverage"
            outlook_events.append(entry)
            continue

        req_start_dt, req_end_dt = wn3_hours
        ev_meta = event.get("metadata") if isinstance(event.get("metadata"), Mapping) else {}
        # A single-sample cadence bin [t0, t0 + 1h] represents one hourly
        # sample at t0; query only that 1h WN3 frame [t0, t0 + 1h) instead of
        # pulling in the next lead past astronomical darkness.
        if bool(ev_meta.get("single_sample_cadence_expanded")) and (req_end_dt - req_start_dt) == _HOUR:
            req_end_dt = req_start_dt
        req_start_utc = _format_utc(req_start_dt)
        req_end_utc = _format_utc(req_end_dt)
        sess_end_dt = req_end_dt + _HOUR
        sess_end_utc = _format_utc(sess_end_dt)
        entry["wn3_window"] = {
            "start_utc": req_start_utc,
            "end_utc": sess_end_utc,
            "start_local": to_st_johns_display(req_start_utc),
            "end_local": to_st_johns_display(sess_end_utc),
            "hour_count": int((sess_end_dt - req_start_dt).total_seconds() // 3600),
        }

        # Stage 3: WN3 scenarios -> event success -> V4 live decision (strict + open comparison).
        live_req = _build_event_live_request(
            event,
            win_start_utc=req_start_utc,
            win_end_utc=sess_end_utc,
            cutoff_utc=now_str,
            mode=mode,
            wn3_pin=wn3_pin,
        )
        session_cfg = {
            "window_start_utc": req_start_utc,
            "window_end_utc": sess_end_utc,
            "setup_seconds": DEFAULT_SETUP_S,
            "pack_up_seconds": DEFAULT_PACKUP_S,
            "recording_duration_seconds": 600.0,
            "exposure_duration_seconds": 600.0,
            "visual_duration_seconds": 600.0,
            "telescope_duration_seconds": 600.0,
        }

        # 3a. Strict live decision (respects Whitbourne unknown access unless explicitly assumed open).
        scenarios_strict = build_scenarios_from_retained_wn3(
            resolved_wn3_path,
            live_request=live_req,
            run_utc=wn3_pin["run_utc"],
            revision=wn3_pin["revision"],
            sites=wn3_sites,
            valid_start_utc=req_start_utc,
            valid_end_utc=req_end_utc,
            decision_cutoff_utc=now_str,
            viewing_direction=vd_strict,
            cloud_reconciliation="envelope",
            now_utc=now_str,
        )
        ev_vis_strict = _build_event_visibility_for_v4(event, vd_strict_by_site)
        ev_success_strict = resolve_event_success_payload({
            "scenarios": scenarios_strict,
            "event_visibility": ev_vis_strict,
            "session": session_cfg,
            "modes": [mode],
            "decision_cutoff_utc": now_str,
            "as_of_utc": now_str,
            "plan_mode": "live_plan" if ev_kind != "simulation" else "simulation",
        })
        decision_strict = resolve_live_decision_payload({
            "decision_cutoff_utc": now_str,
            "as_of_utc": now_str,
            "common_window": {"start_utc": req_start_utc, "end_utc": sess_end_utc},
            "home_policy_id": "home",
            "options": _build_decision_options(
                vd_by_site=vd_strict_by_site,
                whitbourne_access=strict_wb_access,
                cutoff_dt=now_dt,
                win_start_dt=req_start_dt,
                win_end_dt=sess_end_dt,
                evidence_kind=ev_kind,
            ),
            "prices": DEFAULT_PRICES,
            "switch_hurdle": DEFAULT_SWITCH_HURDLE,
            "path_models": ["stationary"],
            "require_all_path_models": True,
            "event_success": ev_success_strict,
            "mode": mode,
            "evidence_kind": ev_kind,
            "plan_mode": "live_plan" if ev_kind != "simulation" else "simulation",
        })
        entry["strict_live_decision"] = _summarize_decision(
            decision_strict,
            conditional_on_site_access=assume_whitbourne_open,
            whitbourne_access_assumed=strict_wb_access,
        )

        # 3b. Weather + horizon what-if comparison (both sites treated as open).
        if strict_wb_access == "verified_open":
            ev_success_open = ev_success_strict
            decision_open = decision_strict
            scenarios_open = scenarios_strict
        else:
            scenarios_open = build_scenarios_from_retained_wn3(
                resolved_wn3_path,
                live_request=live_req,
                run_utc=wn3_pin["run_utc"],
                revision=wn3_pin["revision"],
                sites=wn3_sites,
                valid_start_utc=req_start_utc,
                valid_end_utc=req_end_utc,
                decision_cutoff_utc=now_str,
                viewing_direction=vd_open,
                cloud_reconciliation="envelope",
                now_utc=now_str,
            )
            ev_vis_open = _build_event_visibility_for_v4(event, vd_open_by_site)
            ev_success_open = resolve_event_success_payload({
                "scenarios": scenarios_open,
                "event_visibility": ev_vis_open,
                "session": session_cfg,
                "modes": [mode],
                "decision_cutoff_utc": now_str,
                "as_of_utc": now_str,
                "plan_mode": "live_plan" if ev_kind != "simulation" else "simulation",
            })
            decision_open = resolve_live_decision_payload({
                "decision_cutoff_utc": now_str,
                "as_of_utc": now_str,
                "common_window": {"start_utc": req_start_utc, "end_utc": sess_end_utc},
                "home_policy_id": "home",
                "options": _build_decision_options(
                    vd_by_site=vd_open_by_site,
                    whitbourne_access="verified_open",
                    cutoff_dt=now_dt,
                    win_start_dt=req_start_dt,
                    win_end_dt=sess_end_dt,
                    evidence_kind=ev_kind,
                ),
                "prices": DEFAULT_PRICES,
                "switch_hurdle": DEFAULT_SWITCH_HURDLE,
                "path_models": ["stationary"],
                "require_all_path_models": True,
                "event_success": ev_success_open,
                "mode": mode,
                "evidence_kind": ev_kind,
                "plan_mode": "live_plan" if ev_kind != "simulation" else "simulation",
            })

        comp = _summarize_decision(
            decision_open,
            conditional_on_site_access=True,
            whitbourne_access_assumed="verified_open",
        )
        cov = scenarios_open.get("coverage") or {}
        frames = cov.get("frames") or {}
        comp["site_masses"] = _summarize_site_masses(ev_success_open, mode=mode)
        comp["wn3_coverage"] = {
            "cloud_reconciliation": scenarios_open.get("cloud_reconciliation_policy", "envelope"),
            "paired_complete_members": cov.get("paired_complete_members"),
            "paired_missing_members": cov.get("paired_missing_members"),
            "eligible_frames": frames.get("eligible"),
            "reconciled_frames": frames.get("reconciled"),
            "impossible_frames": frames.get("impossible"),
            "renormalization_applied": bool(cov.get("renormalization_applied")),
        }
        entry["weather_horizon_comparison"] = comp
        outlook_events.append(entry)

    # Sort chronologically by event start UTC.
    outlook_events.sort(key=lambda e: (e["valid_start_utc"], e["event_id"]))

    return {
        "schema_version": OUTLOOK_SCHEMA_VERSION,
        "generated_utc": now_str,
        "generated_local": to_st_johns_display(now_str),
        "display_timezone": DISPLAY_TIMEZONE,
        "window": {
            "days": days,
            "start_utc": now_str,
            "end_utc": end_str,
            "start_local": to_st_johns_display(now_str),
            "end_local": to_st_johns_display(end_str),
        },
        "mode": mode,
        "assume_whitbourne_open": assume_whitbourne_open,
        "include_simulations": include_simulations,
        "simulation_events_excluded_count": 0 if include_simulations else len(sim_events),
        "simulation_events_detected_count": len(sim_events),
        "real_events_count": len(real_events),
        "event_coverage_status": (ev_resp.get("coverage") or {}).get("status", "unknown"),
        "wn3_snapshot": wn3_pin,
        "wn3_gap_reason": wn3_gap_reason,
        "events": outlook_events,
        "read_only": True,
        "network_fetches": 0,
        "silent_fallback_permitted": False,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "private_coordinates_redacted": True,
    }


def _fmt_local_span(ev: Mapping[str, Any]) -> str:
    s = ev["valid_start_local"]
    e = ev["valid_end_local"]
    s_time = s["iso"][11:16]
    e_time = e["iso"][11:16]
    s_txt = f"{s['local_date']} {s_time}"
    if s["local_date"] == e["local_date"]:
        return f"{s_txt}-{e_time} {s['zone']}"
    return f"{s_txt}->{e['local_date'][5:]} {e_time} {e['zone']}"


def _fmt_margin(rng: Sequence[float] | None) -> str:
    if not rng or len(rng) != 2 or rng[0] is None or rng[1] is None:
        return "n/a"
    return f"[{rng[0]:+.3f}, {rng[1]:+.3f}]"


def _fmt_mass(site_mass: Mapping[str, Any] | None) -> str:
    if not site_mass:
        return "n/a"
    p = site_mass.get("pass_mass")
    f = site_mass.get("fail_mass")
    u = site_mass.get("unknown_mass")
    if p is None or f is None or u is None:
        return "n/a"
    return f"P={p:.2f}/F={f:.2f}/U={u:.2f}"


def format_outlook_table(result: Mapping[str, Any]) -> str:
    """Render a concise NST/NDT human-readable table for terminal display."""
    w = result["window"]
    wn3 = result.get("wn3_snapshot")
    lines = [
        f"Avalon 2-Week Live Outlook ({result['mode']}, {result['display_timezone']})",
        f"Window: {w['start_local']['iso']} -> {w['end_local']['iso']} ({w['days']} days)",
        (
            f"Events: {result['real_events_count']} real "
            f"({result['simulation_events_excluded_count']} simulation fixture(s) excluded)"
        ),
        (
            f"WN3: run {wn3['run_local']['iso']} rev {wn3['revision_prefix']} "
            f"({wn3['available_lead_count']} leads, "
            f"{wn3['valid_start_local']['local_date']}..{wn3['valid_end_local']['local_date']})"
            if wn3
            else f"WN3: unavailable ({result.get('wn3_gap_reason')})"
        ),
        (
            "Note: strict_live preserves Whitbourne access=unknown (ADR 0002) unless "
            "--assume-whitbourne-open is passed. Wx+Horizon comparison is conditional on "
            "site access. Probability claim status: uncalibrated-withheld."
        ),
        "",
    ]

    header = (
        f"{'Window (NST/NDT)':<34}  {'Cat':<13}  {'Event':<26}  "
        f"{'Hzn SJ/WB':<11}  {'Strict':<10}  {'Wx+Hzn*':<10}  {'Drive-Home':<18}  {'SJ P/F/U':<19}  {'WB P/F/U':<19}"
    )
    lines.append(header)
    lines.append("-" * len(header))
    for ev in result["events"]:
        span = _fmt_local_span(ev)[:34]
        cat = str(ev["category"])[:13]
        raw_id = str(ev["event_id"])
        title = raw_id.removeprefix("local-horizons-2w-")[:26]
        h = ev["horizon"]
        hzn = f"{h['st-johns']['overall_status'][:4]}/{h['whitbourne']['overall_status'][:4]}"
        strict = ev.get("strict_live_decision")
        comp = ev.get("weather_horizon_comparison")
        if strict is None or comp is None:
            lines.append(
                f"{span:<34}  {cat:<13}  {title:<26}  {hzn:<11}  {'no-wn3':<10}  {'no-wn3':<10}  {'n/a':<18}  {'n/a':<19}  {'n/a':<19}"
            )
            continue
        strict_lbl = str(strict.get("action") or "n/a")[:10]
        comp_lbl = str(comp.get("winner_site_id") or comp.get("action") or "n/a")[:10]
        margin = _fmt_margin(comp.get("drive_vs_home_utility_margin"))
        masses = comp.get("site_masses") or {}
        lines.append(
            f"{span:<34}  {cat:<13}  {title:<26}  {hzn:<11}  {strict_lbl:<10}  {comp_lbl:<10}  "
            f"{margin:<18}  {_fmt_mass(masses.get('st-johns')):<19}  {_fmt_mass(masses.get('whitbourne')):<19}"
        )
    if not result["events"]:
        lines.append("(no real events in requested window)")
    lines.append("")
    lines.append("* Wx+Hzn column assumes both st-johns and whitbourne are open (conditional_on_site_access=true).")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -B -m avalon.live_outlook",
        description="Read-only 2-week V4 live outlook runner for Avalon (zero network).",
    )
    parser.add_argument("--days", type=int, default=14, help="Lookahead window in days (1-90, default 14).")
    parser.add_argument(
        "--mode",
        choices=OBSERVING_MODES,
        default="visual",
        help="Observing mode for V4 evaluation (default visual).",
    )
    parser.add_argument(
        "--assume-whitbourne-open",
        action="store_true",
        help="Explicitly treat Whitbourne as verified_open in strict_live_decision (what-if).",
    )
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit privacy-safe JSON output.")
    parser.add_argument("--now-utc", default=None, help="Optional fixed RFC 3339 UTC timestamp for offline replay.")
    args = parser.parse_args(list(argv) if argv is not None else None)

    result = run_live_outlook(
        days=args.days,
        mode=args.mode,
        assume_whitbourne_open=args.assume_whitbourne_open,
        now_utc=args.now_utc,
    )
    if args.as_json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(format_outlook_table(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
