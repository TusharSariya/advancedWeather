"""Departure and en-route V4 recomputation engine for Avalon (M6.5.5 / #846).

Integrates:
- M6.5.4 (`v4_live_decision.py`, #845): immutable initial stay / wait / drive
  decision contract (`avalon-v4-live-decision/v1`) and common-window evaluation.
- `recheck_history.py` (#734): cutoff-frozen receipt eligibility and late/expired
  evidence exclusion audit.
- `v4_adaptive.py` (#747): exact predeclared single-recheck evaluation on complete
  paired worlds with same-stop fixed baselines and original-plan baselines.

Core guarantees (ADR 0001, ADR 0002, Discussion #682 V4 Section 8):
1. **Four explicit choices:** `recheck`, `delayed_departure`, `continue`, and
   `return` across `home_departure` and `parked_stop` stages. En-route rechecks
   are strictly restricted to legal parked stops (never while driving).
2. **Measurability:** At choice time, the decision rule inspects ONLY the
   cutoff-frozen `recheck_history.DecisionHistory` (received signals up to
   `decision_cutoff_utc`), never latent world outcomes or future openings.
   Identical received histories (including `absent`, `stale`, `uninformative`,
   or `late` exclusions) always yield identical actions across hidden worlds.
3. **Immutability & audit chain:** Recomputing from a frozen prior decision `D0`
   at `t1 >= t0` NEVER mutates `D0`. It produces a new linked revision `D1`
   (`parent_decision_id = D0.decision_id`, exact `prior_decision_sha256` link,
   `prior_decision_preserved = True`) plus a structured `revision_diff`
   explaining every change in received updates, signal, route/deadline status,
   margins, drive/stop hours, and action.
4. **No silent fallback & no uncalibrated probability claims:** Missing, stale,
   expired, late, or uninformative updates trigger explicit costed fallbacks
   (`return` at a parked stop; `recheck`/`delayed_departure`/`stay` at home).
   `silent_fallback_permitted` is always `False` and `probability_claim_status`
   is always `"uncalibrated-withheld"`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy
from datetime import datetime, timedelta
from fractions import Fraction
import hashlib
import json
from pathlib import Path
from typing import Any

from .observing_plan import (
    DISPLAY_TIMEZONE,
    EVIDENCE_KINDS,
    _format_utc,
    canonical_json,
    to_st_johns_display,
)
from .recheck_history import (
    DecisionHistory,
    Exclusion,
    Replay,
    replay_decision as replay_history_at,
)
from .v4_adaptive import (
    AdaptiveCase,
    Continuation,
    FALLBACK_SIGNALS,
    Recheck,
    Stop,
    replay_adaptive,
)
from .v4_live_decision import (
    LiveDecisionError,
    PROBABILITY_CLAIM_STATUS,
    SILENT_FALLBACK_PERMITTED,
    VALID_PLAN_MODES,
    _check_safe_payload as _raw_check_safe_payload,
    _crosses_local_midnight,
    _frac_exact,
    _local_display,
    _nonneg_fraction as _raw_nonneg_fraction,
    _parse_optional_utc as _raw_parse_optional_utc,
    _parse_prices as _raw_parse_prices,
    _parse_utc as _raw_parse_utc,
    _prob_fraction as _raw_prob_fraction,
    _serialize_prices,
    _sha256_hex,
    evaluate_live_decision,
)
from .v4_live_scenarios import M5_REPLAY_BASELINE_751
from .v4_margins import Burden, MassRange, Prices
from .v4_worlds import PolicyOutcome, Unknown, World, WorldKey, join_worlds


RECOMPUTE_SCHEMA_VERSION = "avalon-v4-recompute/v1"
FROZEN_DECISION_SCHEMA_VERSION = "avalon-v4-frozen-decision/v1"
VALID_RECOMPUTE_CHOICES: tuple[str, ...] = (
    "recheck",
    "delayed_departure",
    "continue",
    "return",
)
VALID_STAGES: tuple[str, ...] = ("home_departure", "parked_stop")
VALID_HOME_LOCATIONS: frozenset[str] = frozenset({"home", "origin"})
VALID_PARKED_LOCATIONS: frozenset[str] = frozenset(
    {"legal_parked_stop", "parked_stop", "parked"}
)
FORBIDDEN_DRIVING_LOCATIONS: frozenset[str] = frozenset(
    {"driving", "en_route_unparked", "unparked", "moving", "illegal_stop", "shoulder"}
)
_RECHECK_HISTORY_FIXTURE = (
    Path(__file__).resolve().parents[4]
    / "docs"
    / "experiments"
    / "avalon-recheck"
    / "histories"
    / "simulated.json"
)
_ENVELOPE_ALLOWED_KEYS = frozenset(
    {
        "prior_decision",
        "stage",
        "location_status",
        "decision_cutoff_utc",
        "as_of_utc",
        "common_window",
        "received_updates",
        "signal_config",
        "stop",
        "departure_options",
        "adaptive_worlds",
        "hypotheses",
        "prices",
        "switch_hurdle",
        "numerical_error",
        "evidence_kind",
        "plan_mode",
        "home_policy_id",
        "path_models",
        "require_all_path_models",
        "metadata",
    }
)


class LiveRecomputeError(ValueError):
    """Structured validation, measurability, immutability, or privacy error."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _check_safe_payload(obj: Any, path: str = "") -> None:
    try:
        _raw_check_safe_payload(obj, path)
    except LiveDecisionError as exc:
        raise LiveRecomputeError(exc.code, exc.message) from exc


def _parse_utc(value: Any, label: str) -> datetime:
    try:
        return _raw_parse_utc(value, label)
    except LiveDecisionError as exc:
        raise LiveRecomputeError(exc.code, exc.message) from exc


def _parse_optional_utc(value: Any, label: str) -> datetime | None:
    try:
        return _raw_parse_optional_utc(value, label)
    except LiveDecisionError as exc:
        raise LiveRecomputeError(exc.code, exc.message) from exc


def _nonneg_fraction(value: Any, label: str) -> Fraction:
    try:
        return _raw_nonneg_fraction(value, label)
    except LiveDecisionError as exc:
        raise LiveRecomputeError(exc.code, exc.message) from exc


def _prob_fraction(value: Any, label: str) -> Fraction:
    try:
        return _raw_prob_fraction(value, label)
    except LiveDecisionError as exc:
        raise LiveRecomputeError(exc.code, exc.message) from exc


def _parse_prices(raw: Mapping[str, Any] | None) -> Prices:
    try:
        return _raw_parse_prices(raw)
    except LiveDecisionError as exc:
        raise LiveRecomputeError(exc.code, exc.message) from exc


# ---------------------------------------------------------------------------
# Immutable decision snapshots & hash-chained audit verification
# ---------------------------------------------------------------------------

def _snapshot_core(record: Mapping[str, Any]) -> dict[str, Any]:
    """Extract canonical hashable core of a decision or recompute snapshot."""
    excluded_keys = {"decision_sha256", "prior_snapshot", "integrity_note"}
    return {k: deepcopy(v) for k, v in record.items() if k not in excluded_keys}


def _compute_record_sha256(record: Mapping[str, Any]) -> str:
    return _sha256_hex(canonical_json(_snapshot_core(record)))


def freeze_decision(decision: Mapping[str, Any]) -> dict[str, Any]:
    """Wrap an initial `v4_live_decision` (or compatible dict) into an immutable frozen record.

    Does not mutate the input mapping. Produces a deterministic `decision_sha256`
    that every subsequent recomputation verifies and chains via `prior_decision_sha256`.
    """
    if not isinstance(decision, Mapping):
        raise LiveRecomputeError("invalid_type", "'decision' must be a mapping.")
    _check_safe_payload(decision, "decision.")
    cutoff_raw = decision.get("decision_cutoff_utc")
    cutoff_dt = _parse_utc(cutoff_raw, "decision.decision_cutoff_utc")
    cutoff_s = _format_utc(cutoff_dt)
    action = str(decision.get("action") or "abstain")
    status = str(decision.get("status") or "abstain")

    copied = deepcopy(dict(decision))
    decision_id = str(copied.get("decision_id") or "").strip()
    if not decision_id:
        digest = _sha256_hex(
            canonical_json(
                {
                    "schema_version": FROZEN_DECISION_SCHEMA_VERSION,
                    "cutoff_utc": cutoff_s,
                    "action": action,
                    "status": status,
                    "recommended_policy_id": copied.get("recommended_policy_id"),
                }
            )
        )
        decision_id = f"v4dec-{digest[:24]}"

    frozen: dict[str, Any] = {
        "schema_version": copied.get("schema_version") or FROZEN_DECISION_SCHEMA_VERSION,
        "decision_id": decision_id,
        "parent_decision_id": copied.get("parent_decision_id"),
        "revision_index": int(copied.get("revision_index", 0) or 0),
        "decision_cutoff_utc": cutoff_s,
        "decision_cutoff_local": _local_display(cutoff_s),
        "status": status,
        "action": action,
        "recommended_site_id": copied.get("recommended_site_id"),
        "recommended_policy_id": copied.get("recommended_policy_id"),
        "margin_range": deepcopy(copied.get("margin_range")),
        "drive_hours": copied.get("drive_hours"),
        "wait_hours": copied.get("wait_hours"),
        "common_window": deepcopy(copied.get("common_window")),
        "evidence_kind": str(copied.get("evidence_kind") or "unknown"),
        "has_simulation": bool(copied.get("has_simulation", False)),
        "reasons": list(copied.get("reasons") or ()),
        "received_snapshot_ids": list(copied.get("received_snapshot_ids") or ()),
        "signal": copied.get("signal"),
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "private_coordinates_redacted": True,
    }
    if "decision_sha256" in copied and copied["decision_sha256"] is not None:
        expected_sha = str(copied["decision_sha256"])
        actual_sha = _compute_record_sha256(copied)
        if actual_sha != expected_sha:
            raise LiveRecomputeError(
                "prior_decision_tampered",
                "Supplied decision failed decision_sha256 integrity verification.",
            )
        frozen = deepcopy(copied)
        frozen["decision_sha256"] = expected_sha
        return frozen

    frozen["decision_sha256"] = _compute_record_sha256(frozen)
    return frozen


def _verify_and_copy_prior(prior_decision: Mapping[str, Any]) -> tuple[dict[str, Any], str]:
    """Verify prior decision integrity without mutating it and return `(copy, sha256)`."""
    if not isinstance(prior_decision, Mapping):
        raise LiveRecomputeError("invalid_type", "'prior_decision' must be a mapping.")
    _check_safe_payload(prior_decision, "prior_decision.")
    raw_sha = prior_decision.get("decision_sha256")
    if raw_sha is not None:
        actual = _compute_record_sha256(prior_decision)
        if str(raw_sha) != actual:
            raise LiveRecomputeError(
                "prior_decision_tampered",
                f"prior_decision hash mismatch: expected {raw_sha}, computed {actual}.",
            )
        return deepcopy(dict(prior_decision)), actual
    frozen = freeze_decision(prior_decision)
    return frozen, str(frozen["decision_sha256"])


def verify_decision_chain(chain: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Verify hash links, immutability, and monotonic cutoffs across `[D0, D1, ...]`."""
    if not isinstance(chain, Sequence) or isinstance(chain, (str, bytes)) or not chain:
        raise LiveRecomputeError("invalid_chain", "'chain' must be a non-empty sequence.")
    prev_id: str | None = None
    prev_sha: str | None = None
    prev_cutoff: datetime | None = None
    prev_rev: int | None = None
    for idx, node in enumerate(chain):
        if not isinstance(node, Mapping):
            raise LiveRecomputeError("invalid_chain", f"chain[{idx}] must be a mapping.")
        sha = node.get("decision_sha256")
        if not isinstance(sha, str) or len(sha) != 64:
            raise LiveRecomputeError("invalid_chain", f"chain[{idx}] missing valid decision_sha256.")
        actual_sha = _compute_record_sha256(node)
        if actual_sha != sha:
            raise LiveRecomputeError(
                "prior_decision_tampered",
                f"chain[{idx}] SHA-256 mismatch: expected {sha}, computed {actual_sha}.",
            )
        cutoff_dt = _parse_utc(node.get("decision_cutoff_utc"), f"chain[{idx}].decision_cutoff_utc")
        rev = int(node.get("revision_index", 0) or 0)
        if idx == 0:
            if node.get("parent_decision_id") is not None:
                raise LiveRecomputeError("invalid_chain", "chain[0] must have parent_decision_id=None.")
        else:
            if node.get("parent_decision_id") != prev_id:
                raise LiveRecomputeError(
                    "broken_chain",
                    f"chain[{idx}].parent_decision_id '{node.get('parent_decision_id')}' != '{prev_id}'.",
                )
            if node.get("prior_decision_sha256") != prev_sha:
                raise LiveRecomputeError(
                    "broken_chain",
                    f"chain[{idx}].prior_decision_sha256 does not match chain[{idx - 1}].decision_sha256.",
                )
            if prev_cutoff is not None and cutoff_dt < prev_cutoff:
                raise LiveRecomputeError(
                    "non_monotonic_cutoff",
                    f"chain[{idx}] cutoff precedes chain[{idx - 1}] cutoff (ADR 0001).",
                )
            if prev_rev is not None and rev != prev_rev + 1:
                raise LiveRecomputeError(
                    "invalid_chain",
                    f"chain[{idx}] revision_index must be {prev_rev + 1}, got {rev}.",
                )
        prev_id = str(node.get("decision_id"))
        prev_sha = sha
        prev_cutoff = cutoff_dt
        prev_rev = rev
    return {
        "valid": True,
        "length": len(chain),
        "root_decision_id": str(chain[0].get("decision_id")),
        "head_decision_id": str(chain[-1].get("decision_id")),
        "head_decision_sha256": str(chain[-1].get("decision_sha256")),
    }


# ---------------------------------------------------------------------------
# Measurable signal resolution (STRICTLY from cutoff-frozen DecisionHistory)
# ---------------------------------------------------------------------------

def _elapsed_hours(start: datetime, end: datetime) -> Fraction:
    delta = end - start
    return (
        Fraction(delta.days * 86400 + delta.seconds, 3600)
        + Fraction(delta.microseconds, 3600 * 1_000_000)
    )


def _validate_signal_config(
    signal_config: Mapping[str, Any],
    *,
    stage: str,
    cutoff_dt: datetime,
    window_start_dt: datetime,
    window_end_dt: datetime,
) -> dict[str, Any]:
    if not isinstance(signal_config, Mapping):
        raise LiveRecomputeError("invalid_signal_config", "'signal_config' must be a mapping.")
    feed = str(signal_config.get("feed") or "").strip()
    if not feed:
        raise LiveRecomputeError("missing_field", "signal_config.feed is required.")
    prev_snap = str(signal_config.get("previous_snapshot") or "").strip()
    raw_signals = signal_config.get("signals") or {}
    if not isinstance(raw_signals, Mapping):
        raise LiveRecomputeError("invalid_signal_config", "signal_config.signals must be a mapping.")
    signals: dict[str, str] = {}
    for snap_id, label in raw_signals.items():
        sid = str(snap_id).strip()
        lbl = str(label).strip()
        if not sid or not lbl or lbl in FALLBACK_SIGNALS:
            raise LiveRecomputeError(
                "invalid_signal_config",
                f"Invalid signal lookup entry ({snap_id!r}: {label!r}).",
            )
        signals[sid] = lbl

    action_map_raw = signal_config.get("action_map")
    if not isinstance(action_map_raw, Mapping) or not action_map_raw:
        raise LiveRecomputeError("invalid_signal_config", "signal_config.action_map is required.")
    missing_fallbacks = sorted(FALLBACK_SIGNALS - set(action_map_raw.keys()))
    if missing_fallbacks:
        raise LiveRecomputeError(
            "missing_fallback_signals",
            f"signal_config.action_map must declare fallback actions for: {', '.join(missing_fallbacks)}.",
        )
    allowed_signal_keys = FALLBACK_SIGNALS | set(signals.values())
    extra_keys = sorted(set(action_map_raw.keys()) - allowed_signal_keys)
    if extra_keys:
        raise LiveRecomputeError(
            "invalid_signal_config",
            f"Unexpected signal_config.action_map key(s): {', '.join(extra_keys)}.",
        )
    allowed_actions = (
        {"continue", "return"}
        if stage == "parked_stop"
        else {"recheck", "delayed_departure", "stay", "drive"}
    )
    action_map: dict[str, str] = {}
    for sig_key, act in action_map_raw.items():
        act_s = str(act).strip()
        if act_s not in allowed_actions:
            raise LiveRecomputeError(
                "invalid_action",
                f"action_map['{sig_key}']='{act_s}' is not valid for stage '{stage}' (allowed: {sorted(allowed_actions)}).",
            )
        action_map[str(sig_key)] = act_s

    arrival_dt = (
        _parse_utc(signal_config["arrival"], "signal_config.arrival")
        if signal_config.get("arrival") is not None
        else window_start_dt
    )
    setup_dt = (
        _parse_utc(signal_config["setup"], "signal_config.setup")
        if signal_config.get("setup") is not None
        else arrival_dt
    )
    end_dt = (
        _parse_utc(signal_config["end"], "signal_config.end")
        if signal_config.get("end") is not None
        else window_end_dt
    )
    if not cutoff_dt <= arrival_dt <= setup_dt < end_dt:
        raise LiveRecomputeError(
            "invalid_window",
            "signal_config clocks must satisfy decision_cutoff_utc <= arrival <= setup < end.",
        )

    return {
        "feed": feed,
        "previous_snapshot": prev_snap or "__none__",
        "signals": signals,
        "action_map": action_map,
        "arrival": _format_utc(arrival_dt),
        "setup": _format_utc(setup_dt),
        "end": _format_utc(end_dt),
    }


def _resolve_signal_from_history(
    history: DecisionHistory | None,
    *,
    feed: str,
    cutoff_dt: datetime,
    previous_snapshot: str,
    signals_lookup: Mapping[str, str],
) -> tuple[str, str | None, list[str]]:
    """Derive signal purely from cutoff-frozen `DecisionHistory` (zero future info)."""
    if history is None:
        return "absent", None, ["history_absent"]
    if _parse_utc(history.cutoff, "history.cutoff") != cutoff_dt:
        raise LiveRecomputeError(
            "cutoff_mismatch",
            "DecisionHistory cutoff does not match decision_cutoff_utc.",
        )
    matching = [item for item in history.support if item.feed == feed]
    if len(matching) > 1:
        raise LiveRecomputeError("duplicate_feed", f"Feed '{feed}' repeated in DecisionHistory.")
    if not matching:
        return "absent", None, ["feed_absent"]
    support = matching[0]
    snapshot = support.snapshot
    if snapshot is None:
        reasons = list(support.reasons)
        if "expired" in reasons:
            return "stale", None, reasons
        return "absent", None, reasons or ["missing_snapshot"]
    if _parse_utc(snapshot.complete_receipt, "snapshot.complete_receipt") > cutoff_dt:
        raise LiveRecomputeError(
            "late_receipt_leak",
            "DecisionHistory leaked a snapshot whose complete_receipt exceeds decision_cutoff_utc.",
        )
    snap_id = snapshot.snapshot_id
    if _parse_utc(snapshot.expires, "snapshot.expires") <= cutoff_dt:
        return "stale", snap_id, ["expired"]
    if snap_id == previous_snapshot:
        return "stale", snap_id, ["no_new_snapshot_since_prior_decision"]
    if "validity_ended_before_session" in support.reasons:
        return "stale", snap_id, list(support.reasons)
    if not (support.arrival and support.setup and support.continuous):
        return "uninformative", snap_id, list(support.reasons)
    resolved = signals_lookup.get(snap_id, "uninformative")
    reasons = ["eligible_new_snapshot"] if resolved != "uninformative" else ["unmapped_snapshot_id"]
    return resolved, snap_id, reasons


def _replay_received_updates(
    records: Sequence[Mapping[str, Any]] | None,
    *,
    feed: str,
    cutoff_utc: str,
    arrival_utc: str,
    setup_utc: str,
    end_utc: str,
) -> Replay:
    if records is None:
        records = ()
    if not isinstance(records, Sequence) or isinstance(records, (str, bytes)):
        raise LiveRecomputeError("invalid_updates", "'received_updates' must be a list of snapshot records.")
    # Ensure every record is validated for privacy/uncalibrated claims before replay.
    _check_safe_payload(records, "received_updates.")
    try:
        return replay_history_at(
            list(records),
            feeds=[feed],
            cutoff=cutoff_utc,
            arrival=arrival_utc,
            setup=setup_utc,
            end=end_utc,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise LiveRecomputeError("invalid_update_record", f"Failed to replay received_updates: {exc}") from exc


def _serialize_exclusions(exclusions: Sequence[Exclusion]) -> dict[str, list[str]]:
    late: list[str] = []
    expired: list[str] = []
    missing_receipt: list[str] = []
    other: list[str] = []
    for ex in exclusions:
        if ex.reason == "late":
            late.append(ex.snapshot_id)
        elif ex.reason == "expired":
            expired.append(ex.snapshot_id)
        elif ex.reason == "missing_receipt":
            missing_receipt.append(ex.snapshot_id)
        else:
            other.append(f"{ex.snapshot_id}:{ex.reason}")
    return {
        "late": sorted(set(late)),
        "expired": sorted(set(expired)),
        "missing_receipt": sorted(set(missing_receipt)),
        "other": sorted(set(other)),
    }


def _serialize_history(history: DecisionHistory) -> dict[str, Any]:
    return {
        "cutoff_utc": history.cutoff,
        "cutoff_local": _local_display(history.cutoff),
        "arrival_utc": history.arrival,
        "setup_utc": history.setup,
        "end_utc": history.end,
        "support": [
            {
                "feed": s.feed,
                "snapshot_id": s.snapshot.snapshot_id if s.snapshot else None,
                "issued_utc": s.snapshot.issued if s.snapshot else None,
                "published_utc": s.snapshot.published if s.snapshot else None,
                "complete_receipt_utc": s.snapshot.complete_receipt if s.snapshot else None,
                "expires_utc": s.snapshot.expires if s.snapshot else None,
                "arrival": s.arrival,
                "setup": s.setup,
                "continuous": s.continuous,
                "reasons": list(s.reasons),
            }
            for s in history.support
        ],
    }


# ---------------------------------------------------------------------------
# Revision diff builder (explains exactly what changed between D0 and D1)
# ---------------------------------------------------------------------------

def _delta_float(a: Any, b: Any) -> float | None:
    if a is None or b is None:
        return None
    try:
        return float(b) - float(a)
    except (TypeError, ValueError):
        return None


def _build_revision_diff(
    *,
    prior: Mapping[str, Any],
    new_decision_id: str,
    new_cutoff_utc: str,
    new_action: str,
    new_site_id: str | None,
    new_signal: str,
    new_snapshot_id: str | None,
    exclusions_by_kind: Mapping[str, list[str]],
    new_margin_range: list[float] | None,
    new_drive_hours: float | None,
    new_wait_hours: float | None,
    route_changes: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    prior_cutoff_utc = str(prior["decision_cutoff_utc"])
    prior_cutoff_dt = _parse_utc(prior_cutoff_utc, "prior.decision_cutoff_utc")
    new_cutoff_dt = _parse_utc(new_cutoff_utc, "new.decision_cutoff_utc")
    elapsed_s = (new_cutoff_dt - prior_cutoff_dt).total_seconds()

    prior_snaps = set(str(s) for s in (prior.get("received_snapshot_ids") or ()))
    added_snaps = (
        [new_snapshot_id]
        if new_snapshot_id is not None and new_snapshot_id not in prior_snaps
        else []
    )
    prior_signal = prior.get("signal")
    signal_changed = prior_signal != new_signal

    prior_action = str(prior.get("action") or "abstain")
    prior_site = prior.get("recommended_site_id")
    action_changed = (prior_action != new_action) or (prior_site != new_site_id)

    prior_margin = prior.get("margin_range")
    margin_delta = {
        "from_range": deepcopy(prior_margin),
        "to_range": deepcopy(new_margin_range),
        "delta_low": (
            _delta_float(prior_margin[0], new_margin_range[0])
            if isinstance(prior_margin, list) and len(prior_margin) == 2
            and isinstance(new_margin_range, list) and len(new_margin_range) == 2
            else None
        ),
        "delta_high": (
            _delta_float(prior_margin[1], new_margin_range[1])
            if isinstance(prior_margin, list) and len(prior_margin) == 2
            and isinstance(new_margin_range, list) and len(new_margin_range) == 2
            else None
        ),
    }
    drive_delta = {
        "from_hours": prior.get("drive_hours"),
        "to_hours": new_drive_hours,
        "delta_hours": _delta_float(prior.get("drive_hours"), new_drive_hours),
    }
    wait_delta = {
        "from_hours": prior.get("wait_hours"),
        "to_hours": new_wait_hours,
        "delta_hours": _delta_float(prior.get("wait_hours"), new_wait_hours),
    }

    explanation: list[str] = []
    if added_snaps:
        explanation.append(
            f"Eligible update(s) received by {new_cutoff_utc}: {', '.join(added_snaps)} (signal='{new_signal}')."
        )
    else:
        explanation.append(
            f"No eligible new update received by {new_cutoff_utc} (signal='{new_signal}')."
        )
    if exclusions_by_kind["late"]:
        explanation.append(
            f"Excluded late receipt(s) after cutoff: {', '.join(exclusions_by_kind['late'])}."
        )
    if exclusions_by_kind["expired"]:
        explanation.append(
            f"Excluded expired snapshot(s): {', '.join(exclusions_by_kind['expired'])}."
        )
    if exclusions_by_kind["missing_receipt"]:
        explanation.append(
            f"Excluded snapshot(s) with missing receipt: {', '.join(exclusions_by_kind['missing_receipt'])}."
        )
    if action_changed:
        explanation.append(
            f"Action changed from '{prior_action}' ({prior_site}) to '{new_action}' ({new_site_id})."
        )
    else:
        explanation.append(f"Action remained '{new_action}' ({new_site_id}).")
    if margin_delta["delta_low"] is not None or margin_delta["delta_high"] is not None:
        explanation.append(
            f"Margin range moved from {prior_margin} to {new_margin_range}."
        )
    for rc in route_changes:
        explanation.append(
            f"Route/constraint update for '{rc['choice']}': {rc['detail']}."
        )

    return {
        "parent_decision_id": str(prior["decision_id"]),
        "new_decision_id": new_decision_id,
        "cutoff_changed": {
            "from_utc": prior_cutoff_utc,
            "to_utc": new_cutoff_utc,
            "from_local": _local_display(prior_cutoff_utc),
            "to_local": _local_display(new_cutoff_utc),
            "elapsed_seconds": elapsed_s,
        },
        "received_updates_delta": {
            "added_snapshot_ids": added_snaps,
            "excluded_late_snapshot_ids": list(exclusions_by_kind["late"]),
            "expired_snapshot_ids": list(exclusions_by_kind["expired"]),
            "missing_receipt_snapshot_ids": list(exclusions_by_kind["missing_receipt"]),
            "signal_changed": signal_changed,
            "from_signal": prior_signal,
            "to_signal": new_signal,
        },
        "action_changed": {
            "changed": action_changed,
            "from_action": prior_action,
            "to_action": new_action,
            "from_site_id": prior_site,
            "to_site_id": new_site_id,
        },
        "margin_delta": margin_delta,
        "drive_hours_delta": drive_delta,
        "wait_hours_delta": wait_delta,
        "route_status_changes": list(route_changes),
        "explanation": explanation,
    }


# ---------------------------------------------------------------------------
# Stage 1: Legal parked-stop evaluation (`continue` vs `return` via v4_adaptive)
# ---------------------------------------------------------------------------

def _evaluate_parked_stop_stage(
    *,
    stop_cfg: Mapping[str, Any],
    sig_cfg: Mapping[str, Any],
    history: DecisionHistory,
    signal: str,
    cutoff_dt: datetime,
    prices_obj: Prices,
    switch_hurdle: Fraction,
    numerical_error: Fraction,
    adaptive_worlds: Mapping[str, Any] | None,
) -> dict[str, Any]:
    if not isinstance(stop_cfg, Mapping):
        raise LiveRecomputeError("missing_field", "'stop' configuration is required for stage='parked_stop'.")

    location = str(stop_cfg.get("location") or "redacted legal parked stop").strip()
    decision_at = _format_utc(_parse_utc(stop_cfg.get("decision_at"), "stop.decision_at"))
    occupied_from = _format_utc(_parse_utc(stop_cfg.get("occupied_from"), "stop.occupied_from"))
    at_utc = _format_utc(_parse_utc(stop_cfg.get("at") or _format_utc(cutoff_dt), "stop.at"))
    return_deadline = _format_utc(_parse_utc(stop_cfg.get("return_deadline"), "stop.return_deadline"))
    if _parse_utc(at_utc, "stop.at") != cutoff_dt:
        raise LiveRecomputeError(
            "cutoff_mismatch",
            "stop.at must match decision_cutoff_utc for parked-stop recomputation.",
        )

    decision_dt = _parse_utc(decision_at, "stop.decision_at")
    occupied_dt = _parse_utc(occupied_from, "stop.occupied_from")
    deadline_dt = _parse_utc(return_deadline, "stop.return_deadline")
    if not decision_dt <= occupied_dt <= cutoff_dt <= deadline_dt:
        raise LiveRecomputeError(
            "invalid_stop_clocks",
            "Require stop.decision_at <= stop.occupied_from <= stop.at <= stop.return_deadline.",
        )

    approach_drive = _nonneg_fraction(stop_cfg.get("approach_drive_hours", 0), "stop.approach_drive_hours")
    if approach_drive > _elapsed_hours(decision_dt, occupied_dt):
        raise LiveRecomputeError(
            "approach_drive_exceeds_clock",
            "stop.approach_drive_hours exceeds elapsed time between decision_at and occupied_from.",
        )
    dwell_hours = _elapsed_hours(occupied_dt, cutoff_dt)

    raw_conts = stop_cfg.get("continuations")
    if not isinstance(raw_conts, Mapping) or "return" not in raw_conts:
        raise LiveRecomputeError(
            "missing_abort_continuation",
            "stop.continuations must include an unconditional 'return' branch.",
        )

    feasible_conts: dict[str, Continuation] = {}
    route_changes: list[dict[str, Any]] = []
    choice_status: dict[str, dict[str, Any]] = {}
    for act_name, raw_c in raw_conts.items():
        act = str(act_name).strip()
        if act not in ("continue", "return"):
            raise LiveRecomputeError("invalid_continuation", f"Unsupported stop continuation '{act}'.")
        if not isinstance(raw_c, Mapping):
            raise LiveRecomputeError("invalid_continuation", f"stop.continuations['{act}'] must be a mapping.")
        onward = _nonneg_fraction(raw_c.get("onward_drive_hours", 0), f"continuations[{act}].onward_drive_hours")
        returning = _nonneg_fraction(raw_c.get("return_drive_hours", 0), f"continuations[{act}].return_drive_hours")
        home_at_dt = _parse_utc(raw_c.get("home_at"), f"continuations[{act}].home_at")
        home_at_s = _format_utc(home_at_dt)
        access_status = str(raw_c.get("access_status") or "verified_open")
        reasons: list[str] = []
        if act == "return" and onward != 0:
            raise LiveRecomputeError("invalid_abort", "Unconditional 'return' must have onward_drive_hours=0.")
        if access_status == "closed":
            reasons.append("access_denied")
        elif access_status == "unknown":
            reasons.append("access_unknown")
        if home_at_dt < cutoff_dt:
            reasons.append("home_at_before_stop")
        if home_at_dt > deadline_dt:
            reasons.append("return_deadline_exceeded")
        if onward + returning > _elapsed_hours(cutoff_dt, home_at_dt):
            reasons.append("leg_duration_exceeds_clock")

        total_drive = approach_drive + onward + returning
        if act == "return" and reasons:
            # Unconditional abort itself cannot be feasible if deadline is broken.
            raise LiveRecomputeError(
                "return_deadline_violated_for_abort",
                f"Unconditional 'return' branch is infeasible: {', '.join(reasons)}.",
            )
        if reasons:
            choice_status[act] = {
                "status": "excluded",
                "reasons": reasons,
                "drive_hours": float(total_drive),
                "wait_hours": float(dwell_hours),
                "home_at_utc": home_at_s,
                "site_id": raw_c.get("site_id"),
            }
            route_changes.append({
                "choice": act,
                "status": "excluded",
                "detail": f"Excluded due to {', '.join(reasons)}",
            })
        else:
            feasible_conts[act] = Continuation(onward, returning, home_at_s)
            choice_status[act] = {
                "status": "feasible",
                "reasons": [],
                "drive_hours": float(total_drive),
                "wait_hours": float(dwell_hours),
                "home_at_utc": home_at_s,
                "site_id": raw_c.get("site_id"),
            }

    # Measurable choice selection: strictly a function of `signal` + feasibility.
    desired_action = sig_cfg["action_map"].get(signal, sig_cfg["action_map"]["uninformative"])
    fallback_applied = False
    fallback_reason: str | None = None
    if desired_action in feasible_conts:
        chosen_action = desired_action
    else:
        chosen_action = "return"
        fallback_applied = True
        excl_reasons = choice_status.get(desired_action, {}).get("reasons") or ["continuation_unavailable"]
        fallback_reason = f"{desired_action}_unavailable:{','.join(excl_reasons)}"
        route_changes.append({
            "choice": desired_action,
            "status": "forced_return",
            "detail": f"Forced unconditional 'return' ({fallback_reason})",
        })

    chosen_info = choice_status[chosen_action]
    chosen_drive_h = float(chosen_info["drive_hours"])
    chosen_wait_h = float(chosen_info["wait_hours"])
    chosen_site_id = chosen_info.get("site_id") or (
        stop_cfg.get("destination_site_id") if chosen_action == "continue" else stop_cfg.get("home_site_id", "st-johns")
    )

    adaptive_summary: dict[str, Any] | None = None
    margin_range: list[float] | None = None
    paired_margins_out: list[dict[str, Any]] = []
    if adaptive_worlds is not None:
        adaptive_summary, margin_range, paired_margins_out = _run_v4_adaptive_comparison(
            adaptive_worlds=adaptive_worlds,
            location=location,
            decision_at=decision_at,
            occupied_from=occupied_from,
            at_utc=at_utc,
            return_deadline=return_deadline,
            sig_cfg=sig_cfg,
            history=history,
            approach_drive=approach_drive,
            feasible_conts=feasible_conts,
            prices_obj=prices_obj,
            switch_hurdle=switch_hurdle,
            numerical_error=numerical_error,
        )

    explicit_choices = {
        "recheck": {
            "available": True,
            "stage": "parked_stop",
            "status": "executed_at_stop",
            "dwell_hours": float(dwell_hours),
        },
        "delayed_departure": {
            "available": False,
            "reason": "already_at_parked_stop",
        },
        "continue": {
            "available": "continue" in feasible_conts,
            **choice_status.get("continue", {"status": "excluded", "reasons": ["not_supplied"]}),
        },
        "return": {
            "available": "return" in feasible_conts,
            **choice_status["return"],
        },
    }

    return {
        "action": chosen_action,
        "desired_action_from_signal": desired_action,
        "fallback_applied": fallback_applied,
        "fallback_reason": fallback_reason,
        "recommended_site_id": chosen_site_id,
        "drive_hours": chosen_drive_h,
        "wait_hours": chosen_wait_h,
        "drive_hours_exact": _frac_exact(
            approach_drive + feasible_conts[chosen_action].onward_drive + feasible_conts[chosen_action].return_drive
        ),
        "wait_hours_exact": _frac_exact(dwell_hours),
        "margin_range": margin_range,
        "paired_margins": paired_margins_out,
        "adaptive_comparison": adaptive_summary,
        "explicit_choices": explicit_choices,
        "route_changes": route_changes,
        "status": "decided",
    }


def _run_v4_adaptive_comparison(
    *,
    adaptive_worlds: Mapping[str, Any],
    location: str,
    decision_at: str,
    occupied_from: str,
    at_utc: str,
    return_deadline: str,
    sig_cfg: Mapping[str, Any],
    history: DecisionHistory,
    approach_drive: Fraction,
    feasible_conts: Mapping[str, Continuation],
    prices_obj: Prices,
    switch_hurdle: Fraction,
    numerical_error: Fraction,
) -> tuple[dict[str, Any], list[float] | None, list[dict[str, Any]]]:
    """Compare the adaptive rule against best fixed same-stop and original baselines."""
    originals = tuple(str(x) for x in (adaptive_worlds.get("originals") or ("home", "direct")))
    home_id = str(adaptive_worlds.get("home") or originals[0])
    if home_id not in originals:
        raise LiveRecomputeError("invalid_adaptive_worlds", f"home '{home_id}' must appear in originals.")
    fixed = tuple(sorted(feasible_conts.keys()))
    raw_cases = adaptive_worlds.get("cases")
    if not isinstance(raw_cases, Mapping) or not raw_cases:
        raise LiveRecomputeError("invalid_adaptive_worlds", "adaptive_worlds.cases must be a non-empty mapping.")

    stop_obj = Stop(
        location=location,
        decision_at=decision_at,
        occupied_from=occupied_from,
        at=at_utc,
        return_deadline=return_deadline,
        feed=sig_cfg["feed"],
        previous_snapshot=sig_cfg["previous_snapshot"],
        signals=sig_cfg["signals"],
        abort="return",
    )
    # Build rule restricted to feasible fixed actions so v4_adaptive validates cleanly.
    rule = {
        k: (v if v in feasible_conts else "return")
        for k, v in sig_cfg["action_map"].items()
    }
    cases_map: dict[str, AdaptiveCase] = {}
    for case_name, raw_case in raw_cases.items():
        if not isinstance(raw_case, Mapping):
            raise LiveRecomputeError("invalid_adaptive_worlds", f"Case '{case_name}' must be a mapping.")
        member_weights_raw = raw_case.get("member_weights") or {"fixture-member": "1"}
        member_weights = {
            str(k): _prob_fraction(v, f"case[{case_name}].member_weights[{k}]")
            for k, v in member_weights_raw.items()
        }
        if sum(member_weights.values(), Fraction(0)) != Fraction(1):
            raise LiveRecomputeError(
                "world_mass_not_conserved",
                f"adaptive_worlds case '{case_name}' member_weights must sum to 1/1.",
            )
        raw_worlds = raw_case.get("worlds")
        if not isinstance(raw_worlds, Sequence) or isinstance(raw_worlds, (str, bytes)) or not raw_worlds:
            raise LiveRecomputeError("invalid_adaptive_worlds", f"Case '{case_name}' requires non-empty worlds.")

        worlds: list[World] = []
        outcomes: list[PolicyOutcome] = []
        burdens: dict[tuple[WorldKey, str], Burden] = {}
        rechecks: dict[WorldKey, Recheck] = {}
        domains: dict[str, tuple[Fraction, ...]] = {}
        for d_name, d_vals in (raw_case.get("domains") or {}).items():
            domains[str(d_name)] = tuple(_prob_fraction(v, f"domain[{d_name}]") for v in d_vals)
        key_by_draw: dict[str, WorldKey] = {}

        for idx, w in enumerate(raw_worlds):
            member = str(w.get("member") or "fixture-member")
            draw = str(w.get("draw") or f"w-{idx}")
            wt = _prob_fraction(w.get("weight"), f"case[{case_name}].worlds[{idx}].weight")
            key = WorldKey("v4recompute", "joint", member, draw, "frozen")
            key_by_draw[draw] = key
            worlds.append(World(key, wt))

            q_map = w.get("outcomes") or {}
            b_map = w.get("burdens") or {}
            for pol in (*originals, *fixed):
                if pol not in q_map or q_map[pol] is None:
                    unk = f"missing/{case_name}/{idx}/{pol}"
                    domains.setdefault(unk, (Fraction(0), Fraction(1)))
                    q_val: Fraction | Unknown = Unknown(unk)
                elif isinstance(q_map[pol], Mapping) and "unknown" in q_map[pol]:
                    unk = str(q_map[pol]["unknown"])
                    dom = q_map[pol].get("domain", (0, 1))
                    domains.setdefault(unk, tuple(_prob_fraction(v, f"domain[{unk}]") for v in dom))
                    q_val = Unknown(unk)
                else:
                    q_val = _prob_fraction(q_map[pol], f"outcomes[{pol}]")
                outcomes.append(PolicyOutcome(key, pol, q_val))

            for pol in originals:
                b_raw = b_map.get(pol) or {}
                burdens[(key, pol)] = Burden(
                    _nonneg_fraction(b_raw.get("drive_hours", 0), f"burdens[{pol}].drive_hours"),
                    _nonneg_fraction(b_raw.get("wait_hours", 0), f"burdens[{pol}].wait_hours"),
                )
            # Supply the exact SAME frozen DecisionHistory across every latent world!
            rechecks[key] = Recheck(history, approach_drive, dict(feasible_conts))

        joined = join_worlds("v4recompute", (*originals, *fixed), worlds, outcomes, member_weights, domains)
        mass_ranges: tuple[MassRange, ...] | None = None
        if raw_case.get("mass_ranges"):
            parsed_mr = []
            for mr in raw_case["mass_ranges"]:
                wk = tuple(key_by_draw[str(d)] for d in mr["worlds"])
                parsed_mr.append(MassRange(wk, _prob_fraction(mr["lower"], "mr.lower"), _prob_fraction(mr["upper"], "mr.upper")))
            mass_ranges = tuple(parsed_mr)
        cases_map[str(case_name)] = AdaptiveCase(joined, burdens, rechecks, mass_ranges)

    replay = replay_adaptive(
        cases_map,
        stop=stop_obj,
        fixed=fixed,
        originals=originals,
        rules={"recheck": rule},
        home=home_id,
        prices=prices_obj,
        switch_hurdle=switch_hurdle,
        error_allowance=numerical_error,
    )
    pooled = replay.pooled
    paired_margins: list[dict[str, Any]] = []
    for (left, right), comp in sorted(pooled.margins.comparisons.items()):
        if left == "recheck" or right == home_id:
            ub = comp.utility
            paired_margins.append({
                "candidate": left,
                "rival": right,
                "utility": [float(ub.low.value), float(ub.high.value)] if ub else None,
                "utility_exact": [_frac_exact(ub.low.value), _frac_exact(ub.high.value)] if ub else None,
                "limiting_case": ub.low.witness.case if ub else None,
            })

    # Surface recheck vs best same-stop fixed action margin as primary range.
    same_stop_best = list(pooled.same_stop.best_ids)
    original_best = list(pooled.original.best_ids)
    primary_rival = same_stop_best[0] if same_stop_best else home_id
    primary_comp = pooled.margins.comparisons.get(("recheck", primary_rival))
    margin_range = (
        [float(primary_comp.utility.low.value), float(primary_comp.utility.high.value)]
        if primary_comp and primary_comp.utility is not None
        else None
    )
    vs_home_comp = pooled.margins.comparisons.get(("recheck", home_id))
    vs_same_stop = {
        cand: (
            [float(c.utility.low.value), float(c.utility.high.value)]
            if (c := pooled.margins.comparisons.get(("recheck", cand))) and c.utility is not None
            else None
        )
        for cand in fixed
    }
    per_world_choices = []
    for case_name, ch_map in sorted(replay.choices.items()):
        for (wk, pol), ch in sorted(ch_map.items(), key=lambda item: (item[0][0].latent_draw, item[0][1])):
            if pol == "recheck":
                per_world_choices.append({
                    "case": case_name,
                    "draw": wk.latent_draw,
                    "signal": ch.signal,
                    "action": ch.action,
                    "available": list(ch.available),
                })

    summary = {
        "pooled_status": pooled.margins.status,
        "pooled_winner": pooled.margins.winner,
        "same_stop_candidates": list(pooled.same_stop.candidates),
        "same_stop_best_ids": same_stop_best,
        "original_candidates": list(pooled.original.candidates),
        "original_best_ids": original_best,
        "recheck_vs_same_stop": vs_same_stop,
        "recheck_vs_home": (
            [float(vs_home_comp.utility.low.value), float(vs_home_comp.utility.high.value)]
            if vs_home_comp and vs_home_comp.utility is not None
            else None
        ),
        "per_world_choices": per_world_choices,
        "all_worlds_same_action": len({c["action"] for c in per_world_choices}) <= 1,
    }
    return summary, margin_range, paired_margins


# ---------------------------------------------------------------------------
# Stage 2: Home departure evaluation (`recheck` vs `delayed_departure` vs `stay` / `drive`)
# ---------------------------------------------------------------------------

def _evaluate_home_departure_stage(
    *,
    departure_options: Sequence[Mapping[str, Any]],
    sig_cfg: Mapping[str, Any],
    signal: str,
    cutoff_dt: datetime,
    as_of_dt: datetime,
    common_window: Mapping[str, Any],
    hypotheses: Mapping[str, Mapping[str, Any]] | None,
    prices_obj: Prices,
    switch_hurdle: Fraction,
    numerical_error: Fraction,
    evidence_kind: str,
    plan_mode: str,
    home_policy_id: str,
    path_models: Sequence[str],
    require_all_path_models: bool,
) -> dict[str, Any]:
    if not isinstance(departure_options, Sequence) or isinstance(departure_options, (str, bytes)) or not departure_options:
        raise LiveRecomputeError(
            "invalid_departure_options",
            "'departure_options' must be a non-empty list for stage='home_departure'.",
        )
    window_start_dt = _parse_utc(common_window.get("start_utc"), "common_window.start_utc")
    window_end_dt = _parse_utc(common_window.get("end_utc"), "common_window.end_utc")

    options_by_choice: dict[str, dict[str, Any]] = {}
    v4_options: list[dict[str, Any]] = []
    route_changes: list[dict[str, Any]] = []
    for opt in departure_options:
        if not isinstance(opt, Mapping):
            raise LiveRecomputeError("invalid_departure_options", "Each departure option must be a mapping.")
        choice_name = str(opt.get("choice") or opt.get("policy_id") or "").strip()
        if choice_name not in ("stay", "drive", "delayed_departure", "recheck"):
            raise LiveRecomputeError(
                "invalid_choice",
                f"Invalid home_departure choice '{choice_name}'.",
            )
        policy_id = str(opt.get("policy_id") or choice_name)
        site_id = str(opt.get("site_id") or "st-johns")
        depart_dt = _parse_optional_utc(opt.get("depart_utc"), f"departure_options[{choice_name}].depart_utc")
        deadline_dt = _parse_optional_utc(
            opt.get("return_deadline_utc"),
            f"departure_options[{choice_name}].return_deadline_utc",
        )
        out_s = _nonneg_fraction(opt.get("outbound_seconds", 0), f"{choice_name}.outbound_seconds")
        ret_s = _nonneg_fraction(opt.get("return_seconds", 0), f"{choice_name}.return_seconds")
        wait_s = _nonneg_fraction(opt.get("wait_seconds", 0), f"{choice_name}.wait_seconds")
        setup_s = _nonneg_fraction(opt.get("setup_seconds", 0), f"{choice_name}.setup_seconds")
        packup_s = _nonneg_fraction(opt.get("packup_seconds", 0), f"{choice_name}.packup_seconds")
        access = str(opt.get("access_status") or "verified_open")
        view_st = str(opt.get("viewing_direction_status") or "clear")

        reasons: list[str] = []
        if access == "closed":
            reasons.append("access_denied")
        elif access == "unknown":
            reasons.append("access_unknown")
        if view_st == "obstructed":
            reasons.append("viewing_direction_obstructed")
        elif view_st == "unknown":
            reasons.append("viewing_direction_unknown")
        if depart_dt is not None:
            if depart_dt < cutoff_dt:
                reasons.append("departure_before_cutoff")
            arrive_dt = depart_dt + timedelta(seconds=float(out_s))
            if arrive_dt + timedelta(seconds=float(setup_s)) > window_end_dt:
                reasons.append("arrival_after_window_end")
        if deadline_dt is not None:
            home_again_dt = window_end_dt + timedelta(seconds=float(packup_s + ret_s))
            if home_again_dt > deadline_dt:
                reasons.append("return_deadline_exceeded")

        status = "excluded" if reasons else "feasible"
        if reasons:
            route_changes.append({
                "choice": choice_name,
                "status": "excluded",
                "detail": f"Excluded due to {', '.join(reasons)}",
            })
        options_by_choice[choice_name] = {
            "policy_id": policy_id,
            "site_id": site_id,
            "status": status,
            "reasons": reasons,
            "drive_hours": float((out_s + ret_s) / Fraction(3600)),
            "wait_hours": float(wait_s / Fraction(3600)),
            "depart_utc": _format_utc(depart_dt) if depart_dt else None,
            "depart_local": _local_display(_format_utc(depart_dt)) if depart_dt else None,
            "next_recheck_utc": opt.get("next_recheck_utc"),
        }

        if choice_name in ("stay", "drive", "delayed_departure"):
            v4_kind = "stay" if choice_name == "stay" else ("wait" if choice_name == "delayed_departure" else "drive")
            v4_options.append({
                "policy_id": policy_id,
                "site_id": site_id,
                "kind": v4_kind,
                "outbound_seconds": float(out_s),
                "return_seconds": float(ret_s),
                "wait_seconds": float(wait_s),
                "setup_seconds": float(setup_s),
                "packup_seconds": float(packup_s),
                "depart_utc": _format_utc(depart_dt) if depart_dt else None,
                "return_deadline_utc": _format_utc(deadline_dt) if deadline_dt else None,
                "access_status": access,
                "viewing_direction_status": view_st,
                "evidence_kind": evidence_kind,
            })

    desired = sig_cfg["action_map"].get(signal, sig_cfg["action_map"]["uninformative"])
    fallback_applied = False
    fallback_reason: str | None = None
    # On absent/stale/uninformative signals at home, prefer explicit recheck/delayed_departure/stay.
    if desired in options_by_choice and options_by_choice[desired]["status"] == "feasible":
        chosen = desired
    elif "recheck" in options_by_choice and options_by_choice["recheck"]["status"] == "feasible":
        chosen = "recheck"
        fallback_applied = True
        fallback_reason = f"{desired}_unavailable_falling_back_to_recheck"
    elif "stay" in options_by_choice and options_by_choice["stay"]["status"] == "feasible":
        chosen = "stay"
        fallback_applied = True
        fallback_reason = f"{desired}_unavailable_falling_back_to_stay"
    else:
        chosen = "recheck"
        fallback_applied = True
        fallback_reason = f"{desired}_unavailable"

    v4_eval: dict[str, Any] | None = None
    margin_range: list[float] | None = None
    paired_margins: list[dict[str, Any]] = []
    if hypotheses is not None and v4_options:
        try:
            v4_eval = evaluate_live_decision(
                decision_cutoff_utc=_format_utc(cutoff_dt),
                as_of_utc=_format_utc(as_of_dt),
                common_window=common_window,
                home_policy_id=home_policy_id,
                options=v4_options,
                prices={
                    "preferred_drive_hours": _frac_exact(prices_obj.preferred_drive),
                    "drive": _frac_exact(prices_obj.drive),
                    "excess": _frac_exact(prices_obj.excess),
                    "wait": _frac_exact(prices_obj.wait),
                    "regret": _frac_exact(prices_obj.regret),
                },
                switch_hurdle=_frac_exact(switch_hurdle),
                numerical_error=_frac_exact(numerical_error),
                path_models=path_models,
                require_all_path_models=require_all_path_models,
                hypotheses=hypotheses,
                evidence_kind=evidence_kind,
                plan_mode=plan_mode,
            )
            margin_range = deepcopy(v4_eval.get("margin_range"))
            paired_margins = deepcopy(v4_eval.get("paired_margins") or [])
        except LiveDecisionError as exc:
            raise LiveRecomputeError(exc.code, exc.message) from exc

    info = options_by_choice.get(chosen) or {"site_id": "st-johns", "drive_hours": 0.0, "wait_hours": 0.0}
    explicit_choices = {
        "recheck": {
            "available": options_by_choice.get("recheck", {}).get("status") == "feasible",
            **options_by_choice.get("recheck", {"status": "not_supplied"}),
        },
        "delayed_departure": {
            "available": options_by_choice.get("delayed_departure", {}).get("status") == "feasible",
            **options_by_choice.get("delayed_departure", {"status": "not_supplied"}),
        },
        "continue": {
            "available": False,
            "reason": "not_yet_en_route",
        },
        "return": {
            "available": False,
            "reason": "not_yet_en_route",
        },
    }
    if "stay" in options_by_choice:
        explicit_choices["stay"] = {
            "available": options_by_choice["stay"]["status"] == "feasible",
            **options_by_choice["stay"],
        }
    if "drive" in options_by_choice:
        explicit_choices["drive"] = {
            "available": options_by_choice["drive"]["status"] == "feasible",
            **options_by_choice["drive"],
        }

    return {
        "action": chosen,
        "desired_action_from_signal": desired,
        "fallback_applied": fallback_applied,
        "fallback_reason": fallback_reason,
        "recommended_site_id": info.get("site_id"),
        "drive_hours": float(info.get("drive_hours", 0.0)),
        "wait_hours": float(info.get("wait_hours", 0.0)),
        "drive_hours_exact": _frac_exact(_nonneg_fraction(info.get("drive_hours", 0.0), "drive_hours")),
        "wait_hours_exact": _frac_exact(_nonneg_fraction(info.get("wait_hours", 0.0), "wait_hours")),
        "margin_range": margin_range,
        "paired_margins": paired_margins,
        "v4_live_decision": v4_eval,
        "explicit_choices": explicit_choices,
        "route_changes": route_changes,
        "status": "decided" if v4_eval is None or v4_eval.get("status") == "decided" else str(v4_eval.get("status")),
    }


# ---------------------------------------------------------------------------
# Public entrypoint
# ---------------------------------------------------------------------------

def evaluate_recompute(
    *,
    prior_decision: Mapping[str, Any],
    stage: str,
    location_status: str,
    decision_cutoff_utc: str,
    common_window: Mapping[str, Any],
    signal_config: Mapping[str, Any],
    received_updates: Sequence[Mapping[str, Any]] | None = None,
    as_of_utc: str | None = None,
    stop: Mapping[str, Any] | None = None,
    departure_options: Sequence[Mapping[str, Any]] | None = None,
    adaptive_worlds: Mapping[str, Any] | None = None,
    hypotheses: Mapping[str, Mapping[str, Any]] | None = None,
    prices: Mapping[str, Any] | None = None,
    switch_hurdle: Fraction | float | int | str = Fraction(15, 100),
    numerical_error: Fraction | float | int | str = Fraction(0),
    evidence_kind: str = "unknown",
    plan_mode: str = "live_plan",
    home_policy_id: str = "home",
    path_models: Sequence[str] = ("stationary", "advected", "advected-wide", "strips"),
    require_all_path_models: bool = True,
    metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Recompute a departure or legal-parked-stop V4 decision with immutable chaining."""
    if stage not in VALID_STAGES:
        raise LiveRecomputeError("invalid_stage", f"'stage' must be one of {VALID_STAGES}.")
    if evidence_kind not in EVIDENCE_KINDS:
        raise LiveRecomputeError("invalid_enum", f"'evidence_kind' must be one of {EVIDENCE_KINDS}.")
    if plan_mode not in VALID_PLAN_MODES:
        raise LiveRecomputeError("invalid_enum", f"'plan_mode' must be one of {VALID_PLAN_MODES}.")

    # Enforce legal parked stop invariant BEFORE doing any work.
    loc_norm = str(location_status or "").strip().lower()
    if stage == "parked_stop":
        if loc_norm in FORBIDDEN_DRIVING_LOCATIONS or loc_norm not in VALID_PARKED_LOCATIONS:
            raise LiveRecomputeError(
                "unparked_en_route_recheck_forbidden",
                f"En-route recheck requires a legal parked stop (got location_status='{location_status}'). "
                "Never assume rechecking while driving.",
            )
    elif stage == "home_departure":
        if loc_norm not in VALID_HOME_LOCATIONS:
            raise LiveRecomputeError(
                "invalid_location_status",
                f"stage='home_departure' requires location_status in {sorted(VALID_HOME_LOCATIONS)} "
                f"(got '{location_status}').",
            )

    if metadata is not None:
        _check_safe_payload(metadata, "metadata.")
    if stop is not None:
        _check_safe_payload(stop, "stop.")
    if departure_options is not None:
        _check_safe_payload(departure_options, "departure_options.")
    if adaptive_worlds is not None:
        _check_safe_payload(adaptive_worlds, "adaptive_worlds.")
    if hypotheses is not None:
        _check_safe_payload(hypotheses, "hypotheses.")

    # Verify prior decision integrity and retain immutable deep copy.
    prior_copy, prior_sha = _verify_and_copy_prior(prior_decision)
    prior_cutoff_dt = _parse_utc(prior_copy["decision_cutoff_utc"], "prior_decision.decision_cutoff_utc")

    cutoff_dt = _parse_utc(decision_cutoff_utc, "decision_cutoff_utc")
    if cutoff_dt < prior_cutoff_dt:
        raise LiveRecomputeError(
            "non_monotonic_cutoff",
            "Recompute decision_cutoff_utc cannot precede prior_decision.decision_cutoff_utc (ADR 0001).",
        )
    as_of_dt = _parse_utc(as_of_utc, "as_of_utc") if as_of_utc is not None else cutoff_dt
    cutoff_s = _format_utc(cutoff_dt)
    as_of_s = _format_utc(as_of_dt)

    if not isinstance(common_window, Mapping):
        raise LiveRecomputeError("invalid_window", "'common_window' must be a mapping with start_utc and end_utc.")
    _check_safe_payload(common_window, "common_window.")
    window_start_dt = _parse_utc(common_window.get("start_utc"), "common_window.start_utc")
    window_end_dt = _parse_utc(common_window.get("end_utc"), "common_window.end_utc")
    if window_end_dt <= window_start_dt:
        raise LiveRecomputeError("invalid_window", "common_window.end_utc must be after start_utc.")
    window_start_s = _format_utc(window_start_dt)
    window_end_s = _format_utc(window_end_dt)

    # ADR 0002 gate: simulation evidence cannot satisfy a non-simulation live plan.
    if plan_mode == "live_plan" and (evidence_kind == "simulation" or prior_copy.get("has_simulation")):
        raise LiveRecomputeError(
            "simulation_disallowed_for_non_simulation_plan",
            "Simulation evidence cannot satisfy a live_plan recomputation (ADR 0002).",
        )

    prices_obj = _parse_prices(prices)
    hurdle = _nonneg_fraction(switch_hurdle, "switch_hurdle")
    num_err = _nonneg_fraction(numerical_error, "numerical_error")

    # Step A & B: Freeze received updates strictly at `decision_cutoff_utc`.
    sig_cfg = _validate_signal_config(
        signal_config,
        stage=stage,
        cutoff_dt=cutoff_dt,
        window_start_dt=window_start_dt,
        window_end_dt=window_end_dt,
    )
    replay_obj = _replay_received_updates(
        received_updates,
        feed=sig_cfg["feed"],
        cutoff_utc=cutoff_s,
        arrival_utc=sig_cfg["arrival"],
        setup_utc=sig_cfg["setup"],
        end_utc=sig_cfg["end"],
    )
    signal, snapshot_id, signal_reasons = _resolve_signal_from_history(
        replay_obj.history,
        feed=sig_cfg["feed"],
        cutoff_dt=cutoff_dt,
        previous_snapshot=sig_cfg["previous_snapshot"],
        signals_lookup=sig_cfg["signals"],
    )
    exclusions_by_kind = _serialize_exclusions(replay_obj.exclusions)
    exclusions_serialized = [
        {"feed": ex.feed, "snapshot_id": ex.snapshot_id, "reason": ex.reason}
        for ex in replay_obj.exclusions
    ]

    # Step C: Execute stage-specific measurable choice & exact V4 evaluation.
    if stage == "parked_stop":
        if stop is None:
            raise LiveRecomputeError("missing_field", "'stop' is required for stage='parked_stop'.")
        stage_result = _evaluate_parked_stop_stage(
            stop_cfg=stop,
            sig_cfg=sig_cfg,
            history=replay_obj.history,
            signal=signal,
            cutoff_dt=cutoff_dt,
            prices_obj=prices_obj,
            switch_hurdle=hurdle,
            numerical_error=num_err,
            adaptive_worlds=adaptive_worlds,
        )
    else:
        if departure_options is None:
            raise LiveRecomputeError(
                "missing_field",
                "'departure_options' is required for stage='home_departure'.",
            )
        stage_result = _evaluate_home_departure_stage(
            departure_options=departure_options,
            sig_cfg=sig_cfg,
            signal=signal,
            cutoff_dt=cutoff_dt,
            as_of_dt=as_of_dt,
            common_window=common_window,
            hypotheses=hypotheses,
            prices_obj=prices_obj,
            switch_hurdle=hurdle,
            numerical_error=num_err,
            evidence_kind=evidence_kind,
            plan_mode=plan_mode,
            home_policy_id=home_policy_id,
            path_models=path_models,
            require_all_path_models=require_all_path_models,
        )

    new_action = str(stage_result["action"])
    new_site_id = stage_result.get("recommended_site_id")
    new_margin_range = stage_result.get("margin_range")
    new_drive_h = float(stage_result["drive_hours"])
    new_wait_h = float(stage_result["wait_hours"])
    revision_index = int(prior_copy.get("revision_index", 0) or 0) + 1

    id_digest = _sha256_hex(
        canonical_json(
            {
                "schema_version": RECOMPUTE_SCHEMA_VERSION,
                "parent_decision_id": prior_copy["decision_id"],
                "prior_decision_sha256": prior_sha,
                "revision_index": revision_index,
                "stage": stage,
                "decision_cutoff_utc": cutoff_s,
                "signal": signal,
                "snapshot_id": snapshot_id,
                "action": new_action,
                "recommended_site_id": new_site_id,
                "margin_range": new_margin_range,
                "exclusions": exclusions_serialized,
            }
        )
    )
    new_decision_id = f"v4rec-{id_digest[:24]}"

    revision_diff = _build_revision_diff(
        prior=prior_copy,
        new_decision_id=new_decision_id,
        new_cutoff_utc=cutoff_s,
        new_action=new_action,
        new_site_id=new_site_id,
        new_signal=signal,
        new_snapshot_id=snapshot_id,
        exclusions_by_kind=exclusions_by_kind,
        new_margin_range=new_margin_range,
        new_drive_hours=new_drive_h,
        new_wait_hours=new_wait_h,
        route_changes=stage_result.get("route_changes") or (),
    )

    has_sim = (evidence_kind == "simulation") or bool(prior_copy.get("has_simulation", False))
    reasons = [
        f"stage:{stage}",
        f"signal:{signal}",
        *signal_reasons,
    ]
    if stage_result.get("fallback_applied") and stage_result.get("fallback_reason"):
        reasons.append(f"fallback:{stage_result['fallback_reason']}")
    if exclusions_by_kind["late"]:
        reasons.append("late_updates_excluded")
    if exclusions_by_kind["expired"]:
        reasons.append("expired_updates_excluded")

    result: dict[str, Any] = {
        "schema_version": RECOMPUTE_SCHEMA_VERSION,
        "decision_id": new_decision_id,
        "parent_decision_id": str(prior_copy["decision_id"]),
        "prior_decision_sha256": prior_sha,
        "prior_decision_preserved": True,
        "revision_index": revision_index,
        "stage": stage,
        "location_status": location_status,
        "display_timezone": DISPLAY_TIMEZONE,
        "decision_cutoff_utc": cutoff_s,
        "decision_cutoff_local": _local_display(cutoff_s),
        "as_of_utc": as_of_s,
        "as_of_local": _local_display(as_of_s),
        "common_window": {
            "start_utc": window_start_s,
            "end_utc": window_end_s,
            "start_local": _local_display(window_start_s),
            "end_local": _local_display(window_end_s),
            "duration_seconds": (window_end_dt - window_start_dt).total_seconds(),
            "crosses_local_midnight": _crosses_local_midnight(window_start_s, window_end_s),
        },
        "status": stage_result["status"],
        "action": new_action,
        "desired_action_from_signal": stage_result["desired_action_from_signal"],
        "fallback_applied": bool(stage_result["fallback_applied"]),
        "fallback_reason": stage_result.get("fallback_reason"),
        "recommended_site_id": new_site_id,
        "drive_hours": new_drive_h,
        "drive_hours_exact": stage_result["drive_hours_exact"],
        "wait_hours": new_wait_h,
        "wait_hours_exact": stage_result["wait_hours_exact"],
        "signal": signal,
        "signal_reasons": signal_reasons,
        "received_snapshot_ids": [snapshot_id] if snapshot_id is not None else [],
        "received_history": _serialize_history(replay_obj.history),
        "exclusions": exclusions_serialized,
        "exclusions_by_kind": exclusions_by_kind,
        "measurable_policy": {
            "depends_only_on_received_history": True,
            "latent_outcomes_inspected_at_choice": False,
            "signal_source_feed": sig_cfg["feed"],
            "fallback_signals_declared": sorted(FALLBACK_SIGNALS),
        },
        "explicit_choices": stage_result["explicit_choices"],
        "margin_range": new_margin_range,
        "paired_margins": stage_result.get("paired_margins") or [],
        "prices": _serialize_prices(prices_obj),
        "switch_hurdle": float(hurdle),
        "switch_hurdle_exact": _frac_exact(hurdle),
        "numerical_allowance": float(num_err),
        "numerical_allowance_exact": _frac_exact(num_err),
        "reasons": reasons,
        "revision_diff": revision_diff,
        "prior_snapshot": prior_copy,
        "m5_comparison": {
            "baseline_issue": M5_REPLAY_BASELINE_751["issue"],
            "m5_behavior": (
                "Static replay (/avalon/trip-v4) evaluated parked stop in isolation without "
                "immutable D0->D1 hash chaining, structured revision diffs, or loopback recompute API."
            ),
            "m6_behavior": (
                "Integrates v4_live_decision.py (#845), recheck_history.py (#734), and v4_adaptive.py (#747) "
                "into avalon-v4-recompute/v1 with immutable hash-chained prior decisions, explicit "
                "recheck/delayed_departure/continue/return choices, and strict measurability enforcement."
            ),
        },
        "evidence_kind": evidence_kind,
        "plan_mode": plan_mode,
        "has_simulation": has_sim,
        "silent_fallback_permitted": SILENT_FALLBACK_PERMITTED,
        "demo_fallback_used": False,
        "probability_claim_status": PROBABILITY_CLAIM_STATUS,
        "private_coordinates_redacted": True,
        "handoff_targets": ["M6.6.3/#848"],
    }
    if "adaptive_comparison" in stage_result:
        result["adaptive_comparison"] = stage_result["adaptive_comparison"]
    if "v4_live_decision" in stage_result:
        result["v4_live_decision"] = stage_result["v4_live_decision"]

    result["decision_sha256"] = _compute_record_sha256(result)
    return result


def resolve_recompute_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and execute a JSON envelope from `POST /avalon/v4/recompute`."""
    if not isinstance(payload, Mapping):
        raise LiveRecomputeError("invalid_type", "Request body must be a JSON object.")
    _check_safe_payload(payload, "")
    extra = sorted(set(payload.keys()) - _ENVELOPE_ALLOWED_KEYS)
    if extra:
        raise LiveRecomputeError("unexpected_field", f"Unexpected field(s): {', '.join(extra)}.")
    required = ("prior_decision", "stage", "location_status", "decision_cutoff_utc", "common_window", "signal_config")
    for req_key in required:
        if req_key not in payload:
            raise LiveRecomputeError("missing_field", f"'{req_key}' is required.")
    return evaluate_recompute(
        prior_decision=payload["prior_decision"],
        stage=str(payload["stage"]),
        location_status=str(payload["location_status"]),
        decision_cutoff_utc=payload["decision_cutoff_utc"],
        as_of_utc=payload.get("as_of_utc"),
        common_window=payload["common_window"],
        received_updates=payload.get("received_updates"),
        signal_config=payload["signal_config"],
        stop=payload.get("stop"),
        departure_options=payload.get("departure_options"),
        adaptive_worlds=payload.get("adaptive_worlds"),
        hypotheses=payload.get("hypotheses"),
        prices=payload.get("prices"),
        switch_hurdle=payload.get("switch_hurdle", Fraction(15, 100)),
        numerical_error=payload.get("numerical_error", Fraction(0)),
        evidence_kind=str(payload.get("evidence_kind", "unknown")),
        plan_mode=str(payload.get("plan_mode", "live_plan")),
        home_policy_id=str(payload.get("home_policy_id", "home")),
        path_models=payload.get("path_models", ("stationary", "advected", "advected-wide", "strips")),
        require_all_path_models=bool(payload.get("require_all_path_models", True)),
        metadata=payload.get("metadata"),
    )


# ---------------------------------------------------------------------------
# Pinned #751 synthetic parked-stop request builder (zero special-casing)
# ---------------------------------------------------------------------------

def build_751_parked_stop_request(
    *,
    qualifier: str = "informative",
    hidden_world: str | None = None,
    return_deadline_utc: str = "2027-01-11T02:30:00Z",
    continue_access_status: str = "verified_open",
) -> dict[str, Any]:
    """Build the pinned M5 #751 synthetic legal parked-stop recompute request.

    Matches `routes.py:_trip_v4_adaptive`:
    - `approach_drive_hours = 1/5` (`0.20h`), stop dwell = `01:09Z..01:15Z` (`0.10h`).
    - `continue`: `onward=3/10` (`0.30h`) + `return=1/2` (`0.50h`) -> `1.00h` total drive, `0.10h` stop.
    - `return`: `onward=0` + `return=1/5` (`0.20h`) -> `0.40h` total drive, `0.10h` stop.
    """
    if qualifier not in ("informative", "late", "absent", "uninformative", "expired"):
        raise LiveRecomputeError("invalid_qualifier", f"Unsupported qualifier '{qualifier}'.")
    fixture = json.loads(_RECHECK_HISTORY_FIXTURE.read_text())
    initial, update = deepcopy(fixture["records"][:2])
    if qualifier == "absent":
        records: list[dict[str, Any]] = []
    elif qualifier == "late":
        update["parentReceipts"] = [fixture["arrival"]]  # 21:50-03:30 = 01:20Z > 01:15Z!
        records = [initial, update]
    elif qualifier == "uninformative":
        update["intervals"] = {}
        records = [initial, update]
    elif qualifier == "expired":
        update["expires"] = "2027-01-10T21:40:00-03:30"  # 01:10Z <= 01:15Z!
        initial["expires"] = "2027-01-10T21:40:00-03:30"
        records = [initial, update]
    else:
        records = [initial, update]

    prior_d0 = freeze_decision(
        {
            "decision_id": "v4dec-751-initial-departure",
            "decision_cutoff_utc": "2027-01-11T00:00:00Z",
            "status": "abstain",
            "action": "abstain",
            "recommended_site_id": None,
            "recommended_policy_id": None,
            "margin_range": [-1.08, 0.92],
            "drive_hours": 0.0,
            "wait_hours": 0.0,
            "common_window": {
                "start_utc": "2027-01-11T01:00:00Z",
                "end_utc": "2027-01-11T02:00:00Z",
            },
            "evidence_kind": "simulation",
            "has_simulation": True,
            "reasons": ["timing_weights_unknown"],
            "received_snapshot_ids": [initial["snapshotId"]],
        }
    )

    if hidden_world == "early":
        worlds = [
            {
                "member": "fixture-member",
                "draw": "early",
                "weight": "1",
                "outcomes": {"home": "1", "direct": "0", "continue": "0", "return": "0"},
                "burdens": {
                    "home": {"drive_hours": "0", "wait_hours": "0"},
                    "direct": {"drive_hours": "1", "wait_hours": "0"},
                },
            }
        ]
    elif hidden_world == "late":
        worlds = [
            {
                "member": "fixture-member",
                "draw": "late",
                "weight": "1",
                "outcomes": {"home": "0", "direct": "1", "continue": "1", "return": "0"},
                "burdens": {
                    "home": {"drive_hours": "0", "wait_hours": "0"},
                    "direct": {"drive_hours": "1", "wait_hours": "0"},
                },
            }
        ]
    else:
        worlds = [
            {
                "member": "fixture-member",
                "draw": "early",
                "weight": "1/2",
                "outcomes": {"home": "1", "direct": "0", "continue": "0", "return": "0"},
                "burdens": {
                    "home": {"drive_hours": "0", "wait_hours": "0"},
                    "direct": {"drive_hours": "1", "wait_hours": "0"},
                },
            },
            {
                "member": "fixture-member",
                "draw": "late",
                "weight": "1/2",
                "outcomes": {"home": "0", "direct": "1", "continue": "1", "return": "0"},
                "burdens": {
                    "home": {"drive_hours": "0", "wait_hours": "0"},
                    "direct": {"drive_hours": "1", "wait_hours": "0"},
                },
            },
        ]

    return {
        "prior_decision": prior_d0,
        "stage": "parked_stop",
        "location_status": "legal_parked_stop",
        "decision_cutoff_utc": "2027-01-11T01:15:00Z",
        "as_of_utc": "2027-01-11T01:15:00Z",
        "common_window": {
            "start_utc": "2027-01-11T01:00:00Z",
            "end_utc": "2027-01-11T02:00:00Z",
        },
        "received_updates": records,
        "signal_config": {
            "feed": "branch-cloud",
            "previous_snapshot": initial["snapshotId"],
            "signals": {update["snapshotId"]: "opening-update"},
            "arrival": fixture["arrival"],
            "setup": fixture["setup"],
            "end": fixture["end"],
            "action_map": {
                "opening-update": "continue",
                "stale": "return",
                "absent": "return",
                "uninformative": "return",
            },
        },
        "stop": {
            "location": "synthetic legal turnout",
            "decision_at": "2027-01-11T00:00:00Z",
            "occupied_from": "2027-01-11T01:09:00Z",
            "at": "2027-01-11T01:15:00Z",
            "return_deadline": return_deadline_utc,
            "approach_drive_hours": "1/5",
            "home_site_id": "st-johns",
            "destination_site_id": "whitbourne",
            "continuations": {
                "return": {
                    "site_id": "st-johns",
                    "onward_drive_hours": "0",
                    "return_drive_hours": "1/5",
                    "home_at": "2027-01-11T01:27:00Z",
                    "access_status": "verified_open",
                },
                "continue": {
                    "site_id": "whitbourne",
                    "onward_drive_hours": "3/10",
                    "return_drive_hours": "1/2",
                    "home_at": "2027-01-11T02:26:00Z",
                    "access_status": continue_access_status,
                },
            },
        },
        "adaptive_worlds": {
            "home": "home",
            "originals": ["home", "direct"],
            "cases": {
                "stationary": {
                    "member_weights": {"fixture-member": "1"},
                    "worlds": worlds,
                }
            },
        },
        "prices": {
            "preferred_drive_hours": "1",
            "drive": "0.08",
            "excess": "0",
            "wait": "0.05",
            "regret": "0",
        },
        "switch_hurdle": "0.15",
        "evidence_kind": "simulation",
        "plan_mode": "simulation",
    }
