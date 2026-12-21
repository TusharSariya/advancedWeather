"""Synthetic availability and route integrity, no provider execution."""
import csv
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).parent
HEADER = 'source,route,product_version,access,disposition,purpose,reconsideration,checked_utc,evidence'.split(',')
KEY = HEADER[:4]
PURPOSE = {'query': 'observer geometry', 'file': 'long batch inputs',
           'interactive': 'manual cross-check', 'local-synthetic': 'offline receipt checks'}


def validate(original, proposed):
    def keys(rows):
        result = [tuple(r[k] for k in KEY) for r in rows]
        if len(set(result)) != len(result):
            raise ValueError('duplicate route')
        return set(result)
    if keys(original) != keys(proposed):
        raise ValueError('coverage mismatch')
    for r in proposed:
        if set(r) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in r.values()):
            raise ValueError('missing evidence')
        if r['disposition'] not in {'Keep', 'Fallback', 'Historical only', 'Deferred', 'Rejected'}:
            raise ValueError('invalid disposition')
        if r['purpose'] != PURPOSE[r['route']]:
            raise ValueError('incorrect purpose')


def check(select, fixture):
    with (ROOT / 'routes.csv').open() as f:
        original = list(csv.DictReader(f))
    with (ROOT / 'dispositions.csv').open() as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == HEADER
        proposed = list(reader)
    validate(original, proposed)
    validate(list(reversed(original)), list(reversed(proposed)))
    invalid = [proposed[:-1], proposed + [proposed[0]]]
    for field, value in [('disposition', 'Ready'), ('purpose', 'weather forecast'),
                         ('evidence', ' '), ('access', 'paid'), ('extra', 'unexpected')]:
        changed = deepcopy(proposed)
        changed[0][field] = value
        invalid.append(changed)
    for rows in invalid:
        try:
            validate(original, rows)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid recommendation accepted')
    try:
        validate(original + [original[0]], proposed)
    except ValueError:
        pass
    else:
        raise AssertionError('duplicate original accepted')

    cutoff = fixture['cutoff']
    coast = dict(deepcopy(fixture['records'][0]), target='599')
    inland = dict(deepcopy(coast), site=[-53.55, 47.42, 0.05], id='inland')
    for row in inland['rows']:
        row['az'] += 1
        row['el'] -= 1

    def pair(records, time):
        # Extended synthetic contract requires target identity as well as the
        # existing selector's site, scale, convention, epochs and receipt guards.
        records = [r for r in records if r.get('target') == '599']
        chosen = [select(records, time, r['site']) for r in (coast, inland)]
        return chosen if all(chosen) else None

    early = [coast, inland]
    late = [dict(deepcopy(r), fixture_revision=2, received='2027-01-10T00:10:00Z') for r in early]
    assert pair(early, cutoff) == early
    assert pair(early + late, cutoff) == early
    assert pair(late + early, cutoff) == early
    assert pair(early + late, late[0]['received']) == late
    assert pair([coast], cutoff) is None
    for field, value in [('received', None), ('received', late[0]['received']),
                         ('target', '5'), ('center', '500@399'), ('apparent', 'REFRACTED')]:
        bad = [dict(deepcopy(r), **{field: value}) for r in early]
        assert pair(bad, cutoff) is None
    stale = deepcopy(early)
    for r in stale:
        r['rows'][1]['valid'] = '2027-01-09T02:00:00Z'
    assert pair(stale, cutoff) is None
    print('PASS availability route integrity and two-site receipt/identity cases')
