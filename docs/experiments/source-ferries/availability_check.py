"""Offline recommendation integrity and ferry receipt evidence."""
import csv
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = (*KEY, 'disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence')
PURPOSES = {
    'terminal-json': 'terminal disruption context',
    'schedules': 'planned crossing times',
    'human-status': 'human crossing confirmation',
    'retained': 'receipt-qualified crossing replay',
}


def validate(original, proposed):
    def keys(rows):
        result = [tuple(r[k] for k in KEY) for r in rows]
        if len(result) != len(set(result)):
            raise ValueError('duplicate route')
        return set(result)
    if keys(original) != keys(proposed):
        raise ValueError('route coverage')
    for row in proposed:
        if set(row) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in row.values()):
            raise ValueError('blank or malformed evidence')
        if row['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('invalid disposition')
        if row['purpose'] != PURPOSES[row['route']]:
            raise ValueError('unsupported ferry purpose')
        if row['checked_utc'] != '2026-12-21':
            raise ValueError('review date differs')


def check(select):
    with (ROOT / 'routes.csv').open(newline='') as f:
        original = list(csv.DictReader(f))
    with (ROOT / 'dispositions.csv').open(newline='') as f:
        reader = csv.DictReader(f)
        assert tuple(reader.fieldnames) == HEADER
        proposed = list(reader)
    validate(original, proposed)
    validate(original, list(reversed(proposed)))
    invalid = [proposed[:-1], proposed + [proposed[0]]]
    for field, value in [('disposition', 'Ready'), ('purpose', 'queue forecast'),
                         ('evidence', ' '), ('checked_utc', ''), ('access', 'paid')]:
        changed = deepcopy(proposed)
        next(r for r in changed if r['route'] == 'terminal-json')[field] = value
        invalid.append(changed)
    for rows in invalid:
        try:
            validate(original, rows)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid recommendation accepted')
    early = dict(terminal='A', start='2027-01-01T00:00:00Z',
                 end='2027-02-01T00:00:00Z', state='cancelled',
                 received='2027-01-09T23:30:00Z', queue_minutes=None)
    late = dict(early, state='scheduled', received='2027-01-10T00:10:00Z')
    for site in ('St Johns', 'Whitbourne'):
        # Identical hypothetical crossing requirement, not geographic coverage.
        assert select([early]) == 'cancelled'
        assert select([early, late]) == select([late, early]) == 'cancelled'
        assert select([early, late], '2027-01-10T00:10:00Z') == 'scheduled'
        for changes in ({'received': None}, {'received': late['received']},
                        {'terminal': 'B'}, {'end': '2027-01-01T00:00:00Z'}):
            assert select([dict(early, **changes)]) == 'unknown', site
    print('PASS availability route coverage, negative tables and two-site synthetic cutoff')
