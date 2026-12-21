"""Offline catalogue-context replay and route recommendations."""
import csv
from copy import deepcopy
from pathlib import Path

P = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = list(KEY) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']
ALLOWED = {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}


def validate(original, rows):
    def keys(items):
        values = [tuple(r[k] for k in KEY) for r in items]
        if len(values) != len(set(values)):
            raise ValueError('duplicate route')
        return set(values)
    if keys(original) != keys(rows):
        raise ValueError('route coverage')
    for row in rows:
        if set(row) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in row.values()):
            raise ValueError('incomplete evidence')
        if row['disposition'] not in ALLOWED or row['purpose'] != 'target catalogue context':
            raise ValueError('invalid recommendation')


def replay(rows, cutoff, identity):
    eligible = [r for r in rows if r['received'] and r['received'] <= cutoff
                and r['ids'] == [identity] and r['epoch'] and r['frame']]
    return max(eligible, key=lambda r: (r['received'], r['revision'])) if eligible else None


def future_position_eligible(row):
    return bool(row and row['epoch'] and row['frame'] and
                row['pmra'] is not None and row['pmdec'] is not None)


def check(fixture):
    with (P / 'routes.csv').open(newline='') as f:
        original = list(csv.DictReader(f))
    with (P / 'dispositions.csv').open(newline='') as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == HEADER
        rows = list(reader)
    validate(original, rows)
    validate(original, rows[::-1])
    bad = [rows[:-1], rows + [rows[0]]]
    for field, value in [('disposition', 'Ready'), ('purpose', 'forecast'),
                         ('evidence', ''), ('access', 'paid')]:
        changed = deepcopy(rows)
        changed[0][field] = value
        bad.append(changed)
    for invalid in bad:
        try:
            validate(original, invalid)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid table accepted')
    early = dict(fixture, revision=1)
    late = dict(early, revision=2, received='2027-01-10T00:10:00Z', ra_hours=3)
    cutoff = '2027-01-10T00:00:00Z'
    for site in ('St Johns', 'Whitbourne'):
        assert replay([early, late], cutoff, 'synthetic') == early
        assert replay([late, early], late['received'], 'synthetic') == late
        assert not future_position_eligible(early)
    for change in ({'received': None}, {'received': late['received']},
                   {'ids': ['wrong']}, {'ids': ['synthetic', 'other']}, {'epoch': None}):
        assert replay([dict(early, **change)], cutoff, 'synthetic') is None
    known_motion = dict(early, pmra=1, pmdec=2)
    assert future_position_eligible(known_motion)
    assert not future_position_eligible(dict(known_motion, pmdec=None))
    print('PASS route integrity and synthetic identity/epoch/receipt replay')
