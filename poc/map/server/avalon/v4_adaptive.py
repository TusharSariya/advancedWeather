"""Evaluate predeclared single-recheck policies on complete paired worlds."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from fractions import Fraction

from .recheck_history import DecisionHistory, SnapshotRef, Support
from .timeline_index import stamp
from .v4_margins import Burden, Case, MassRange, Prices, Result, compare_margins
from .v4_worlds import JointWorlds, Number, WorldKey


FALLBACK_SIGNALS = frozenset(("stale", "absent", "uninformative"))


@dataclass(frozen=True)
class Stop:
    location: str  # Redacted label for the shared qualified stop
    decision_at: str
    occupied_from: str
    at: str
    return_deadline: str
    feed: str
    previous_snapshot: str
    signals: Mapping[str, str]  # Eligible snapshot ID to declared signal
    abort: str


@dataclass(frozen=True)
class Continuation:
    onward_drive: Number  # Hours, starting at the recheck
    return_drive: Number  # Hours, including on the outage branch
    home_at: str


@dataclass(frozen=True)
class Recheck:
    history: DecisionHistory | None
    approach_drive: Number  # Hours, counted once per policy
    continuations: Mapping[str, Continuation]  # Only qualified routes at this stop


@dataclass(frozen=True)
class AdaptiveCase:
    worlds: JointWorlds  # Original and continuation qualities on the same event window
    original_burdens: Mapping[tuple[WorldKey, str], Burden]
    rechecks: Mapping[WorldKey, Recheck]
    mass_ranges: tuple[MassRange, ...] | None = None


@dataclass(frozen=True)
class Choice:
    signal: str
    action: str
    available: tuple[str, ...]


@dataclass(frozen=True)
class Baselines:
    candidates: tuple[str, ...]
    best_ids: tuple[str, ...]  # Weakly best throughout the compared library


@dataclass(frozen=True)
class Evaluation:
    margins: Result
    same_stop: Baselines
    original: Baselines


@dataclass(frozen=True)
class AdaptiveReplay:
    cases: Mapping[str, Case]
    choices: Mapping[str, Mapping[tuple[WorldKey, str], Choice]]
    pooled: Evaluation
    by_case: Mapping[str, Evaluation]
    evidence: str = "synthetic"


def _id(value):
    return isinstance(value, str) and bool(value) and value == value.strip()


def _hours(value):
    try:
        if isinstance(value, bool) or not isinstance(value, Number):
            raise ValueError
        result = Fraction(str(value)) if isinstance(value, float) else Fraction(value)
        if result >= 0:
            return result
    except (ValueError, OverflowError):
        pass
    raise ValueError("drive hours must be finite and nonnegative")


def _time(value):
    if not isinstance(value, str):
        raise ValueError("expected an offset-aware timestamp")
    return stamp(value)


def _elapsed(start, end):
    delta = end - start
    return Fraction(delta.days * 86400 + delta.seconds, 3600) + Fraction(delta.microseconds, 3600000000)


def _signal(stop, at, history):
    if history is None:
        return "absent"
    if (not isinstance(history, DecisionHistory) or _time(history.cutoff) != at
            or not isinstance(history.support, tuple)
            or any(not isinstance(item, Support) for item in history.support)):
        raise ValueError("supply only #734 history at the declared recheck clock")
    matching = [item for item in history.support if item.feed == stop.feed]
    if len(matching) > 1:
        raise ValueError("history repeats the declared feed")
    if not matching:
        return "absent"
    support = matching[0]
    snapshot = support.snapshot
    if snapshot is None:
        return "stale" if "expired" in support.reasons else "absent"
    if not isinstance(snapshot, SnapshotRef) or not _id(snapshot.snapshot_id):
        raise ValueError("expected a snapshot reference from #734")
    if _time(snapshot.complete_receipt) > at:
        raise ValueError("history contains a late complete receipt")
    if (_time(snapshot.expires) <= at or snapshot.snapshot_id == stop.previous_snapshot
            or "validity_ended_before_session" in support.reasons):
        return "stale"
    if not (support.arrival and support.setup and support.continuous):
        return "uninformative"
    return stop.signals.get(snapshot.snapshot_id, "uninformative")


def _stop_burdens(stop, clocks, row, fixed):
    if not isinstance(row, Recheck) or not isinstance(row.continuations, Mapping):
        raise ValueError("each world requires qualified recheck route evidence")
    if not row.continuations.keys() <= set(fixed) or stop.abort not in row.continuations:
        raise ValueError("stop requires a qualified unconditional abort and declared continuations")
    decision, occupied, at, deadline = clocks
    approach = _hours(row.approach_drive)
    if approach > _elapsed(decision, occupied):
        raise ValueError("approach drive exceeds time before the stop")
    delay = _elapsed(occupied, at)
    burdens = {}
    for action, route in row.continuations.items():
        if not isinstance(route, Continuation):
            raise ValueError("expected continuation legs and return time")
        onward = _hours(route.onward_drive)
        returning = _hours(route.return_drive)
        home_at = _time(route.home_at)
        if not at <= home_at <= deadline or onward + returning > _elapsed(at, home_at):
            raise ValueError("continuation legs exceed the available round-trip clock")
        if action == stop.abort and onward:
            raise ValueError("unconditional abort travels directly from the stop")
        burdens[action] = Burden(approach + onward + returning, delay)
    return burdens


def _expand(case, stop, clocks, fixed, originals, rules):
    if not isinstance(case, AdaptiveCase) or not isinstance(case.worlds, JointWorlds):
        raise ValueError("expected an AdaptiveCase with joined worlds")
    joined = case.worlds
    keys = {world.key for world in joined.worlds}
    actions = originals + fixed
    if set(joined.policies) != set(actions):
        raise ValueError("world table must contain the declared original and stop actions")
    required = {(key, policy) for key in keys for policy in originals}
    if (not isinstance(case.original_burdens, Mapping) or case.original_burdens.keys() != required
            or not isinstance(case.rechecks, Mapping) or case.rechecks.keys() != keys):
        raise ValueError("supply recheck routes and every original burden for each world")
    indexes = {policy: index for index, policy in enumerate(joined.policies)}
    burdens, choices, worlds = dict(case.original_burdens), {}, []
    for world in joined.worlds:
        key = world.key
        recheck = case.rechecks[key]
        route_burdens = _stop_burdens(stop, clocks, recheck, fixed)
        signal = _signal(stop, clocks[2], recheck.history)
        desired = {action: action for action in fixed}
        desired.update((name, rule.get(signal, rule["uninformative"])) for name, rule in rules.items())
        qualities = [world.qualities[indexes[action]] for action in originals]
        available = tuple(sorted(route_burdens))
        for policy, action in desired.items():
            selected = action if action in route_burdens else stop.abort
            qualities.append(world.qualities[indexes[selected]])
            burdens[key, policy] = route_burdens[selected]
            choices[key, policy] = Choice(signal, selected, available)
        worlds.append(replace(world, qualities=tuple(qualities)))
    table = replace(joined, policies=actions + tuple(rules), worlds=tuple(worlds))
    return Case(table, burdens, case.mass_ranges), choices


def _baselines(result, candidates):
    def weakly_beats(left, right):
        pair = result.comparisons.get((left, right))
        return pair is not None and pair.utility is not None and pair.utility.low.value >= 0

    best = () if not result.comparisons else tuple(
        left for left in candidates
        if all(left == right or weakly_beats(left, right) for right in candidates)
    )
    return Baselines(candidates, best)


def replay_adaptive(
    cases: Mapping[str, AdaptiveCase], *, stop: Stop, fixed: tuple[str, ...],
    originals: tuple[str, ...], rules: Mapping[str, Mapping[str, str]], home: str,
    prices: Prices, switch_hurdle: Number = 0, error_allowance: Number = 0,
    unresolved: tuple[str, ...] = (),
) -> AdaptiveReplay:
    """Compare frozen actions and policies without inspecting latent outcomes at choice time."""
    if (not isinstance(stop, Stop) or not all(map(_id, (stop.location, stop.feed, stop.abort,
                                                      stop.previous_snapshot)))
            or not isinstance(stop.signals, Mapping)
            or any(not _id(key) or not _id(value) or value in FALLBACK_SIGNALS
                   for key, value in stop.signals.items())):
        raise ValueError("invalid stop or frozen snapshot signal lookup")
    clocks = tuple(map(_time, (stop.decision_at, stop.occupied_from, stop.at, stop.return_deadline)))
    if not clocks[0] <= clocks[1] <= clocks[2] <= clocks[3]:
        raise ValueError("require ordered decision, stop occupancy, recheck and return timestamps")
    if (not isinstance(fixed, tuple) or not isinstance(originals, tuple)
            or not isinstance(rules, Mapping) or not rules or stop.abort not in fixed or home not in originals):
        raise ValueError("declare stop actions including abort, original actions including home, and adaptive rules")
    ids = originals + fixed + tuple(rules)
    if not all(map(_id, ids)) or len(ids) != len(set(ids)):
        raise ValueError("each action and policy requires a distinct ID")
    for rule in rules.values():
        if (not isinstance(rule, Mapping) or not FALLBACK_SIGNALS <= rule.keys()
                or not rule.keys() <= (FALLBACK_SIGNALS | set(stop.signals.values()))
                or any(not _id(action) or action not in fixed for action in rule.values())):
            raise ValueError("rules must map declared signals to stop actions, including stale, absent and uninformative")
    if (not isinstance(prices, Prices) or not isinstance(cases, Mapping) or not cases
            or not all(map(_id, cases))):
        raise ValueError("supply prices and named finite synthetic cases")
    tables, choices = {}, {}
    for name, case in cases.items():
        tables[name], choices[name] = _expand(case, stop, clocks, fixed, originals, rules)

    def evaluate(subset):
        result = compare_margins(
            subset, home=home, prices=prices, switch_hurdle=switch_hurdle,
            error_allowance=error_allowance, unresolved=unresolved,
        )
        return Evaluation(result, _baselines(result, fixed), _baselines(result, originals))

    pooled = evaluate(tables)
    by_case = {name: evaluate({name: table}) for name, table in tables.items()} if len(tables) > 1 else {
        next(iter(tables)): pooled,
    }
    return AdaptiveReplay(tables, choices, pooled, by_case)
