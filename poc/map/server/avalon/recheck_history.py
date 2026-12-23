"""Freeze evidence available at a trip decision and audit later exclusions."""

from dataclasses import dataclass

from .timeline_index import IDENTITY, build_index, local, stamp, utc


@dataclass(frozen=True)
class SnapshotRef:
    snapshot_id: str
    identity: tuple
    issued: str
    published: str | None
    receipt: str
    complete_receipt: str
    parent_receipts: tuple[str, ...]
    expires: str
    instants: tuple[str, ...]
    intervals: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Support:
    feed: str
    snapshot: SnapshotRef | None
    arrival: bool
    setup: bool
    continuous: bool
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class DecisionHistory:
    cutoff: str
    arrival: str
    setup: str
    end: str
    support: tuple[Support, ...]

    def display_times(self):
        """Produce independent America/St_Johns labels for the UTC decision."""
        return {name: local(getattr(self, name)) for name in ('cutoff', 'arrival', 'setup', 'end')}


@dataclass(frozen=True)
class Exclusion:
    feed: str
    snapshot_id: str
    reason: str


@dataclass(frozen=True)
class Replay:
    history: DecisionHistory
    exclusions: tuple[Exclusion, ...]


def _time(row, key):
    return stamp(row[key]) if row.get(key) is not None else None


def _eligibility(row, cutoff):
    init = stamp(row['initialization'])
    issued = _time(row, 'issued')
    release = _time(row, 'published')
    observed = _time(row, 'observationTime')
    receipt = _time(row, 'receipt')
    parents = tuple(stamp(value) if value is not None else None for value in row['parentReceipts'])
    if any(value > cutoff for value in (init, issued, release, observed, receipt, *parents)
           if value is not None):
        return 'late'
    if receipt is None or None in parents:
        return 'missing_receipt'
    if stamp(row['expires']) <= cutoff:
        return 'expired'
    if row.get('ready') is not True or issued is None:
        return 'unverified'
    if issued > (release or receipt) or (release is not None and release > receipt):
        return 'clock_conflict'
    return None


def _reference(row, native):
    cached = set(row['cachedTimes'])
    intervals = tuple(sorted(tuple(bounds) for valid, bounds in row['intervals'].items()
                             if valid in cached))
    instants = tuple(valid for valid in row['cachedTimes'] if valid not in row['intervals'])
    return SnapshotRef(
        native['snapshotId'], tuple(row[key] for key in IDENTITY), utc(stamp(native['issued'])),
        row['published'], utc(stamp(native['receipt'])), row['receipt'],
        tuple(row['parentReceipts']), row['expires'], instants, intervals,
    )


def _coverage(feed, snapshot, arrival, setup, end, unavailable):
    if snapshot is None:
        return Support(feed, None, False, False, False, ('missing_snapshot', *sorted(unavailable)))

    instants = {stamp(value) for value in snapshot.instants}
    intervals = [tuple(map(stamp, bounds)) for bounds in snapshot.intervals]

    def at(when):
        return when in instants or any(lo <= when < hi for lo, hi in intervals)

    through = setup
    for lo, hi in intervals:
        if lo > through:
            break
        through = max(through, hi)
    at_arrival, at_setup, continuous = at(arrival), at(setup), through >= end
    reasons = []
    if not at_arrival:
        reasons.append('arrival_unsupported')
    if not at_setup:
        reasons.append('setup_unsupported')
    if not continuous:
        reasons.append('interval_unsupported')
    if (instants or intervals) and all(t < setup for t in instants) and all(hi <= setup for _, hi in intervals):
        reasons.append('validity_ended_before_session')
    if not (instants or intervals):
        reasons.append('missing_cached_coverage')
    return Support(feed, snapshot, at_arrival, at_setup, continuous, tuple(reasons))


def replay_decision(records, *, feeds, cutoff, arrival, setup, end):
    """Produce one cutoff's immutable history plus a retrospective audit.

    Each named feed is one site/product/field/statistic/grid. Its records use
    timeline_index metadata plus an immutable snapshotId, issued (or None),
    explicit parentReceipts including None for an unverified required receipt,
    and ready=True only for integrity-checked predictive evidence. expires
    is the effective retention deadline including required parents. Do not
    supply observation or ensemble scenario records as predictive evidence.

    Pin the freshest eligible revision per feed. Explicit cached intervals
    support [start, end); other cached native validTimes are points. Arrival
    and setup are point checks and the session is [setup, end). Exclusions
    may include evidence first seen later and are for audit only.
    """
    cutoff, arrival, setup, end = map(stamp, (cutoff, arrival, setup, end))
    if not cutoff <= arrival <= setup < end:
        raise ValueError('Require cutoff <= arrival <= setup < end')
    feeds = tuple(feeds)
    if len(set(feeds)) != len(feeds) or not feeds:
        raise ValueError('Require distinct requested feeds')

    candidates = {feed: [] for feed in feeds}
    exclusions, references = [], {}
    unavailable = {feed: set() for feed in feeds}
    for row in records:
        feed = row['feed']
        if feed not in candidates:
            continue
        snapshot = row['snapshotId']
        if not isinstance(snapshot, str) or not snapshot:
            raise ValueError('Require a snapshot reference')
        reason = _eligibility(row, cutoff)
        if reason is not None:
            exclusions.append(Exclusion(feed, snapshot, reason))
            if reason not in ('late', 'missing_receipt'):
                unavailable[feed].add(reason)
            continue
        if snapshot in references:
            raise ValueError('Duplicate eligible snapshot reference')
        candidates[feed].append(row)
        references[snapshot] = row

    support = []
    for feed, rows in candidates.items():
        indexed = build_index(rows, anchor=utc(cutoff), cutoff=utc(cutoff), now=utc(cutoff))['records']
        for row in rows:
            if not row['validTimes']:
                unavailable[feed].add('missing_validity')
                exclusions.append(Exclusion(feed, row['snapshotId'], 'missing_validity'))
        if len({tuple(row[key] for key in ('model', 'source', 'field', 'statistic', 'grid'))
                for row in indexed}) > 1:
            raise ValueError('A feed must describe a single product and grid')
        ranks = [(stamp(row['initialization']), stamp(row['receipt'])) for row in indexed]
        if len(set(ranks)) != len(ranks):
            raise ValueError('Ambiguous revision order within feed')
        newest = max(zip(ranks, indexed), default=None)
        selected = _reference(newest[1], references[newest[1]['snapshotId']]) if newest else None
        support.append(_coverage(feed, selected, arrival, setup, end, unavailable[feed]))

    history = DecisionHistory(utc(cutoff), utc(arrival), utc(setup), utc(end), tuple(support))
    return Replay(history, tuple(sorted(exclusions, key=lambda item: (item.feed, item.snapshot_id))))
