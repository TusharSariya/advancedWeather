"""Synthetic executable specification. Python 3.9+ and system IANA tzdata."""
import json
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo


def instant(value):
    value = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if value.utcoffset() is None:
        raise ValueError('offset_required')
    return value.astimezone(timezone.utc)


def local(value, fold=None):
    wall = datetime.fromisoformat(value)
    if wall.tzinfo is not None:
        raise ValueError('use_instant_for_offset_input')
    zone = ZoneInfo('America/St_Johns')
    candidates = {}
    for f in (0, 1):
        candidate = wall.replace(tzinfo=zone, fold=f).astimezone(timezone.utc)
        if candidate.astimezone(zone).replace(tzinfo=None) == wall:
            candidates[f] = candidate
    if not candidates:
        raise ValueError('nonexistent_local_time')
    if len(set(candidates.values())) > 1 and fold is None:
        raise ValueError('ambiguous_local_time')
    if fold is not None and fold not in (0, 1):
        raise ValueError('invalid_fold')
    return candidates[0 if fold is None else fold]


def select(records, cutoff):
    """One explicitly requested run/member/field/valid slot. Immutable records."""
    cutoff = instant(cutoff)
    excluded, eligible, seen = {}, [], {}
    for record in sorted(records, key=lambda r: r['id']):
        identifier = record['id']
        receipt = record['received']
        if receipt['state'] != 'known':
            excluded[identifier] = 'unknown_receipt'
            continue
        received = instant(receipt['utc'])
        if received > cutoff:
            continue  # Not present in the historical decision manifest.
        if record['kind'] != 'forecast':
            excluded[identifier] = 'outcome_only'
            continue
        issue = instant(record['issued'])
        publication = record['published']
        published = instant(publication['utc']) if publication['state'] == 'known' else None
        if issue > received or (published and not issue <= published <= received):
            excluded[identifier] = 'clock_conflict'
            continue
        identity = (record['revision'], record['content_id'])
        if identity in seen:
            excluded[identifier] = 'duplicate_of:' + seen[identity]
        else:
            seen[identity] = identifier
            eligible.append(record)
    revisions = {}
    for r in eligible:
        revisions.setdefault(r['revision'], set()).add(r['content_id'])
    conflicts = {rev for rev, values in revisions.items() if len(values) > 1}
    if conflicts:
        for r in eligible:
            excluded[r['id']] = 'revision_conflict'
        eligible = []  # Do not silently fall back when latest content is disputed.
    winner = max(eligible, key=lambda r: r['revision'], default=None)
    for r in eligible:
        if r != winner:
            excluded[r['id']] = 'superseded'
    return {'selected': winner['id'] if winner else None,
            'excluded': dict(sorted(excluded.items()))}


def main():
    if not __debug__:
        raise RuntimeError("Run without -O so proof assertions execute")
    records = json.loads(Path(__file__).with_name('examples.json').read_text())
    a, b, observation = records
    early, later = '2027-01-10T00:00:00Z', '2027-01-10T00:10:00Z'
    assert select(records, early) == select([a], early) == {'selected': 'A', 'excluded': {}}
    assert select(records, later) == {'selected': 'B', 'excluded': {'A': 'superseded'}}
    assert select(records, '2027-01-10T03:00:00Z')['excluded']['O'] == 'outcome_only'
    duplicate = dict(a, id='A-copy')
    assert select([a, duplicate], early)['excluded'] == {'A-copy': 'duplicate_of:A'}
    unknown = dict(a, id='unknown', received={'state': 'unknown'})
    assert select([unknown], early)['excluded'] == {'unknown': 'unknown_receipt'}
    bad = dict(a, id='bad', issued='2027-01-10T01:00:00Z')
    assert select([bad], early)['excluded'] == {'bad': 'clock_conflict'}
    missing = dict(a, published={'state': 'missing'})
    assert select([missing], early)['selected'] == 'A'
    conflict = dict(a, id='conflict', content_id='different-payload')
    assert select([a, conflict], early)['selected'] is None
    assert select(list(reversed(records)), later) == select(records, later)
    assert local('2027-01-09T20:30:00') == instant(early)
    assert local('2027-11-07T01:30:00', 0) == instant('2027-11-07T04:00:00Z')
    assert local('2027-11-07T01:30:00', 1) == instant('2027-11-07T05:00:00Z')
    for wall, reason in [('2027-11-07T01:30:00', 'ambiguous_local_time'),
                         ('2027-03-14T02:30:00', 'nonexistent_local_time')]:
        try:
            local(wall)
        except ValueError as error:
            assert str(error) == reason
        else:
            raise AssertionError(wall)
    print('PASS: replay, equality, outcome, duplicate, unknown, conflict, missing publication, order and DST cases')
    print(json.dumps({'00:00Z': select(records, early), '00:10Z': select(records, later)}, sort_keys=True))


if __name__ == '__main__':
    main()
