"""Freeze qualified Avalon forecast inputs for one UTC decision window."""

from datetime import timedelta
from math import isfinite

from .timeline_index import local, stamp, utc

SCHEMA_VERSION = 1
FIELD_KEYS = ('meaning', 'layer', 'units', 'cadenceSeconds', 'timeSupport')


def _pin(catalogue, sources, cutoff, now):
    pinned = {}
    identities, ranks = set(), set()
    for run in catalogue:
        source = run['source']
        if source not in sources or run.get('ready') is not True or run.get('receiptVerified') is not True:
            continue
        parents = run['parents']
        if any(parent.get('receiptVerified') is not True for parent in parents):
            continue
        init = stamp(run['initialization'])
        revision = run['revision']
        identity = source, init, revision
        if not revision or identity in identities:
            raise ValueError('Missing or duplicate run revision')
        identities.add(identity)
        received = stamp(run['receipt'])
        expires = stamp(run['expires'])
        published = stamp(run['published']) if run['published'] is not None else None
        parent_receipts = [stamp(parent['receipt']) for parent in parents]
        parent_expiries = [stamp(parent['expires']) for parent in parents]
        complete_receipt = max([received, *parent_receipts])
        expiry = min([expires, *parent_expiries])
        if max(init, complete_receipt, published or init) > cutoff or expiry <= now:
            continue
        rank = init, complete_receipt
        if (source, rank) in ranks:
            raise ValueError('Ambiguous eligible revisions')
        ranks.add((source, rank))
        previous = pinned.get(source)
        if previous is None or rank > previous[0]:
            provenance = {
                'model': run['model'], 'initialization': utc(init), 'revision': revision,
                'published': utc(published) if published is not None else None,
                'receipt': utc(received), 'completeReceipt': utc(complete_receipt),
                'recordExpires': utc(expires), 'expires': utc(expiry),
                'parents': [dict(id=parent['id'], receipt=utc(receipt), expires=utc(parent_expiry))
                            for parent, receipt, parent_expiry in zip(parents, parent_receipts, parent_expiries)],
            }
            pinned[source] = (rank, provenance, run['fields'])
    return pinned


def _unit_scale(requested, native):
    if any(native[key] != requested[key] for key in FIELD_KEYS if key != 'units'):
        return None
    if native['units'] == requested['units']:
        return 1
    if native['meaning'] == 'cloud_cover' and native['units'] == '%' and requested['units'] == '1':
        return 0.01
    return None


def _sample(raw, scale):
    if raw is None:
        return dict(status='missing_sample', value=None)
    if raw['mask'] is not None:
        return dict(status='masked_cell', value=None, mask=raw['mask'])
    value = raw['value']
    if type(value) not in (float, int) or not isfinite(value):
        raise ValueError('Unmasked sample must have a finite numeric value')
    return dict(status='value', value=value * scale, nativeValue=value)


def _series(field, scale, point, intervals, steps):
    location = field['locations'].get(point, dict(status='missing_footprint'))
    position = {'status': location['status']}
    if location['status'] == 'located':
        if location['gridVersion'] != field['gridVersion']:
            position['status'] = 'identity_mismatch'
        else:
            position.update({key: location[key] for key in ('gridVersion', 'cellId', 'center')})
    slots = []
    for interval, step in zip(intervals, steps):
        slot = dict(valid=interval[1], interval=interval, tracks={})
        if position['status'] != 'located':
            slot['status'] = position['status']
        elif step is None:
            slot['status'] = 'missing_step'
        elif step['interval'] != interval:
            slot.update(status='incompatible_interval', nativeInterval=step['interval'])
        else:
            slot['status'] = 'present'
            samples = step['samples'].get(point, {})
            slot['tracks'] = {track: _sample(samples.get(track), scale) for track in field['trackIds']}
        slots.append(slot)
    return dict(point=point, position=position, slots=slots)


def build_manifest(catalogue, *, sources, field, points, valid_times, cutoff, now, evidence):
    """Consume qualified, run-level catalogue rows and local point lookup results.

    A source adapter must supply the explicit run revision and all required
    parents. Per-frame map digests alone cannot establish a common revision.
    """
    cutoff, now = stamp(cutoff), stamp(now)
    if cutoff > now:
        raise ValueError('Cutoff exceeds cache clock')
    field = {key: field[key] for key in FIELD_KEYS}
    if evidence not in ('synthetic', 'retained'):
        raise ValueError('Explicit evidence type required')
    if not sources or len(set(sources)) != len(sources) or not points or len(set(points)) != len(points):
        raise ValueError('Expected distinct sources and comparison point IDs')
    cadence_seconds = field['cadenceSeconds']
    support = field['timeSupport']
    if type(cadence_seconds) is not int or cadence_seconds <= 0 or support not in ('instant', 'interval'):
        raise ValueError('Invalid cadence or time support')
    cadence = timedelta(seconds=cadence_seconds)
    times = list(map(stamp, valid_times))
    if not times or times[0] < cutoff or any(b - a != cadence for a, b in zip(times, times[1:])):
        raise ValueError('Expected a shared future window at the requested cadence')
    duration = cadence if support == 'interval' else timedelta(0)
    intervals = [[utc(time - duration), utc(time)] for time in times]
    if stamp(intervals[0][0]) < cutoff:
        raise ValueError('Expected a shared future window at the requested cadence')
    pinned = _pin(catalogue, sources, cutoff, now)
    results = []
    for source in sources:
        if source not in pinned:
            results.append(dict(source=source, status='no_eligible_run'))
            continue
        _, run, fields = pinned[source]
        matches = [(native, scale) for native in fields if (scale := _unit_scale(field, native)) is not None]
        if len(matches) > 1:
            raise ValueError('Ambiguous compatible fields in pinned revision')
        if not matches:
            results.append(dict(source=source, status='incompatible_field', run=run))
            continue
        native, scale = matches[0]
        track_ids = native['trackIds']
        if not track_ids or len(set(track_ids)) != len(track_ids):
            raise ValueError('Expected distinct track IDs')
        by_valid = {}
        for step in native['steps']:
            start, end = map(stamp, step['interval'])
            if end < start or start < stamp(run['initialization']):
                raise ValueError('Invalid native interval')
            bounds = [utc(start), utc(end)]
            valid = bounds[1]
            if valid in by_valid:
                raise ValueError('Duplicate valid step in pinned field')
            by_valid[valid] = dict(interval=bounds, samples=step['samples'])
        steps = [by_valid.get(interval[1]) for interval in intervals]
        results.append(dict(source=source, status='pinned', run=run, gridVersion=native['gridVersion'],
                            nativeField={key: native[key] for key in FIELD_KEYS}, statistic=native['statistic'],
                            trackIds=track_ids, series=[_series(native, scale, point, intervals, steps)
                                                       for point in points]))
    return dict(schemaVersion=SCHEMA_VERSION, evidence=evidence, cutoff=utc(cutoff), now=utc(now), field=field,
                window=[dict(valid=bounds[1], interval=bounds, local=local(bounds[1])) for bounds in intervals],
                points=list(points), sources=results)
