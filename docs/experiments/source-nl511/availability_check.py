"""Offline recommendation integrity and additional event replay cases."""
import csv
from copy import deepcopy
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = list(KEY) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']
PURPOSES = {'events': 'closure constraints', 'public map': 'human context',
            'notifications': 'automated constraints', 'historical archive': 'exact replay',
            'synthetic local': 'offline regression'}


def validate(original, proposed):
    def keys(rows):
        result = [tuple(r[k] for k in KEY) for r in rows]
        if len(result) != len(set(result)):
            raise ValueError('duplicate route')
        return set(result)
    if keys(original) != keys(proposed):
        raise ValueError('route coverage')
    for r in proposed:
        if set(r) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in r.values()):
            raise ValueError('blank or malformed row')
        if r['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('disposition')
        if r['purpose'] != PURPOSES[r['route']]:
            raise ValueError('event route purpose')
        datetime.strptime(r['checked_utc'], '%Y-%m-%d')


def check(route, select, records):
    original = list(csv.DictReader((ROOT / 'routes.csv').open()))
    with (ROOT / 'dispositions.csv').open() as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == HEADER
        proposed = list(reader)
    validate(original, proposed)
    validate(original, list(reversed(proposed)))
    bad = [proposed[:-1], proposed + [proposed[0]]]
    for field, value in [('purpose', 'weather forecast'), ('access', 'anonymous'),
                         ('disposition', 'Operational'), ('evidence', ' '),
                         ('checked_utc', 'yesterday')]:
        changed = deepcopy(proposed)
        next(r for r in changed if r['route'] == 'events')[field] = value
        bad.append(changed)
    for rows in bad:
        try:
            validate(original, rows)
        except ValueError:
            pass
        else:
            raise AssertionError('bad recommendation accepted')
    cutoff = datetime.fromisoformat('2027-01-10T00:00:00+00:00')
    arrival = datetime.fromisoformat('2027-01-10T02:00:00+00:00')
    early, late = records
    assert select([early], cutoff) == select([early, late], cutoff) == early
    assert select([late], cutoff) is None
    assert route([dict(early, segment='other-site')], cutoff, arrival) == 'unknown'
    assert route([dict(early, received=None)], cutoff, arrival) == 'unknown'
    assert route(records, datetime.fromisoformat(late['received']), arrival) == 'unknown'
    print('PASS availability: five route keys, seven negative tables and event replay integrity')
