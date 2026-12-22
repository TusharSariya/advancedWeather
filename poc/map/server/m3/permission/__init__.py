"""Synthetic full-trip access evidence evaluator. No real-site qualification."""
from datetime import datetime
from zoneinfo import ZoneInfo


def instant(value):
    if not isinstance(value, str) or not value.endswith('Z') or 'T' not in value:
        raise ValueError('timestamp must be explicit UTC with Z')
    result = datetime.fromisoformat(value[:-1] + '+00:00')
    if len(value) < 20:
        raise ValueError('timestamp requires seconds')
    return result


def interval(value):
    start, end = map(instant, value)
    if end <= start:
        raise ValueError('interval must have positive duration')
    return start, end


def covered(start, end, windows):
    cursor = start
    for left, right in sorted(windows):
        if left > cursor:
            break
        if right > cursor:
            cursor = right
        if cursor >= end:
            return True
    return False


def evaluate_access(trip, records, cutoff_utc):
    """Return JSON-safe component/leg evidence. Caller specifies every required leg.

    Each leg names required permission/physical segment IDs. Records are immutable
    claims; conflicts are unresolved without caller-supplied reconciled evidence.
    Opening intervals are exhaustive within the record's effective range.
    """
    cutoff = instant(cutoff_utc)
    legs = trip['legs']
    if not legs or len({leg['id'] for leg in legs}) != len(legs):
        raise ValueError('nonempty uniquely identified legs required')
    if len({r['id'] for r in records}) != len(records):
        raise ValueError('duplicate evidence ID')
    outputs = []
    previous_end = None
    for leg in legs:
        start, end = interval([leg['startUtc'], leg['endUtc']])
        if start < cutoff or (previous_end is not None and start != previous_end):
            raise ValueError('legs must be contiguous, ordered and after cutoff')
        previous_end = end
        checks = []
        for kind in ('permission', 'physical'):
            segments = leg.get(kind, [])
            if not segments:
                checks.append({'kind': kind, 'segment': None, 'status': 'unresolved',
                               'reason': 'required_segments_missing', 'evidenceIds': []})
            for segment in segments:
                applicable, holds = [], []
                for record in records:
                    if (record['siteId'], record['kind'], record['segment']) != (trip['siteId'], kind, segment):
                        continue
                    ZoneInfo(record['sourceTimezone'])
                    if record['status'] not in ('open', 'closed', 'unknown'):
                        raise ValueError('invalid evidence status')
                    issued = instant(record['issuedUtc'])
                    receipt = record.get('completeReceiptUtc')
                    if receipt is None or instant(receipt) > cutoff or issued > cutoff:
                        continue
                    if instant(receipt) < issued:
                        raise ValueError('receipt precedes issue')
                    left, right = interval(record['effectiveUtc'])
                    if record.get('expiresUtc') is None or instant(record['expiresUtc']) < end:
                        holds.append(record['id'])
                        continue
                    if record['status'] == 'closed' and left < end and right > start:
                        applicable.append((record['id'], 'closed'))
                        continue
                    if left > start or right < end:
                        holds.append(record['id'])
                        continue
                    windows = [interval(w) for w in record.get('openingUtc', [])]
                    state = record['status']
                    if state == 'open' and not covered(start, end, windows):
                        state = 'closed'
                    applicable.append((record['id'], state))
                states = {state for _, state in applicable}
                ids = sorted([identifier for identifier, _ in applicable] + holds)
                if len(states) > 1:
                    status, reason = 'unresolved', 'conflicting_evidence'
                elif states == {'closed'}:
                    status, reason = 'blocked', 'closed_or_outside_opening'
                elif holds:
                    status, reason = 'unresolved', 'stale_or_incomplete_coverage'
                elif states == {'open'}:
                    status, reason = 'accepted', 'full_leg_covered'
                else:
                    status, reason = 'unresolved', 'permission_or_access_unknown'
                checks.append(dict(kind=kind, segment=segment, status=status,
                                   reason=reason, evidenceIds=ids))
        outputs.append({'id': leg['id'], 'startUtc': leg['startUtc'], 'endUtc': leg['endUtc'],
                        'startLocal': start.astimezone(ZoneInfo('America/St_Johns')).isoformat(),
                        'endLocal': end.astimezone(ZoneInfo('America/St_Johns')).isoformat(),
                        'checks': checks})
    deadline = trip.get('returnDeadlineUtc')
    return_status = ('unresolved' if deadline is None else
                     'accepted' if previous_end <= instant(deadline) else 'blocked')
    def aggregate(states):
        return 'blocked' if 'blocked' in states else 'unresolved' if 'unresolved' in states else 'accepted'
    dimensions = {kind: aggregate([c['status'] for leg in outputs for c in leg['checks'] if c['kind'] == kind])
                  for kind in ('permission', 'physical')}
    return {'synthetic': True, 'siteId': trip['siteId'], 'cutoffUtc': cutoff_utc,
            'status': aggregate([*dimensions.values(), return_status]),
            **dimensions, 'returnConstraint': return_status, 'legs': outputs}
