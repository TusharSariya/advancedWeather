"""Synthetic availability and route review for #79, offline only."""
import csv
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = list(KEY) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']
PURPOSE = {'three-day': 'regional geomagnetic context', '27-day': 'advance planning',
           'NCEI archive': 'historical edition study'}


def validate(original, rows):
    def keys(items):
        result = [tuple(r[k] for k in KEY) for r in items]
        if len(result) != len(set(result)):
            raise ValueError('duplicate')
        return set(result)
    if keys(original) != keys(rows):
        raise ValueError('coverage')
    for r in rows:
        if set(r) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in r.values()):
            raise ValueError('fields')
        if r['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('disposition')
        if r['purpose'] != PURPOSE[r['route']]:
            raise ValueError('product role')


def check(select, instant):
    with (ROOT/'routes.csv').open() as f:
        original = list(csv.DictReader(f))
    with (ROOT/'dispositions.csv').open() as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == HEADER
        rows = list(reader)
    validate(original, rows)
    validate(original, rows[::-1])
    invalid = [rows[:-1], rows + [rows[0]]]
    for field, value in [('purpose', 'local alert'), ('disposition', 'Ready'),
                         ('evidence', ' '), ('access', 'invented'), (None, ['extra'])]:
        changed = deepcopy(rows)
        next(r for r in changed if r['route'] == '27-day')[field] = value
        invalid.append(changed)
    for changed in invalid:
        try:
            validate(original, changed)
        except ValueError:
            pass
        else:
            raise AssertionError('bad table accepted')

    cutoff = '2027-01-10T00:00:00Z'
    target = '2027-01-10T02:00:00Z'
    a = dict(id='context', product='three-day', issued='2027-01-09T12:30:00Z',
             received='2027-01-09T23:50:00Z', start='2027-01-10T00:00:00Z',
             end='2027-01-10T03:00:00Z', revision=1, kind='forecast')
    def context(records, decision):
        return select([r for r in records if r['kind'] == 'forecast'
                       and instant(r['start']) <= instant(target) < instant(r['end'])], decision)
    late = dict(a, revision=2, received='2027-01-10T00:10:00Z')
    for site in ('St Johns', 'Whitbourne'):
        assert context([a, late], cutoff) == a, site
        assert context([late, a], cutoff) == a
        assert context([a, late], late['received']) == late
    for bad in [dict(a, received=None), late, dict(a, product='27-day'),
                dict(a, kind='observation'), dict(a, start='2027-01-09T00:00:00Z',
                end='2027-01-09T03:00:00Z')]:
        assert context([bad], cutoff) is None
    print('PASS availability route integrity, target containment and shared regional replay')
