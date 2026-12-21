"""Offline route recommendations and object-specific replay checks."""
import csv
from copy import deepcopy
from pathlib import Path

P = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = (*KEY, 'disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence')
PURPOSE = {'orbit-query': 'single-object orbital context',
           'catalogue': 'bulk orbital context',
           'retained-solutions': 'evidenced orbital replay'}


def validate(original, rows):
    def keys(table):
        values = [tuple(r[k] for k in KEY) for r in table]
        if len(values) != len(set(values)):
            raise ValueError('duplicate key')
        return set(values)
    if keys(original) != keys(rows):
        raise ValueError('coverage mismatch')
    for r in rows:
        if set(r) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in r.values()):
            raise ValueError('blank or extra field')
        if r['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('invalid disposition')
        if r['purpose'] != PURPOSE[r['route']]:
            raise ValueError('wrong orbital purpose')
        if r['checked_utc'] != '2026-12-21':
            raise ValueError('review date mismatch')


def check(select, solutions):
    with (P / 'routes.csv').open(newline='') as f:
        original = list(csv.DictReader(f))
    with (P / 'dispositions.csv').open(newline='') as f:
        reader = csv.DictReader(f)
        assert tuple(reader.fieldnames) == HEADER
        rows = list(reader)
    validate(original, rows)
    validate(original, list(reversed(rows)))
    bad_tables = [rows[:-1], rows + [rows[0]]]
    for field, value in [('purpose', 'local pointing'), ('disposition', 'Ready'),
                         ('evidence', ''), ('access', 'invented'),
                         ('checked_utc', 'unknown'), ('extra', 'unexpected')]:
        changed = deepcopy(rows)
        next(r for r in changed if r['route'] == 'orbit-query')[field] = value
        bad_tables.append(changed)
    for table in bad_tables:
        try:
            validate(original, table)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid recommendation accepted')
    cutoff = '2027-01-10T00:00:00Z'
    def object_at(records, time):
        return select([r for r in records if r['designation'] == 'synthetic-object'], time)
    a = next(r for r in solutions if r['revision'] == 'A')
    b = next(r for r in solutions if r['revision'] == 'B')
    assert object_at([a], cutoff) == object_at([a, b], cutoff) == a
    assert object_at([a, b], '2027-01-10T00:10:00Z') == b
    for changed in [dict(a, received=None), dict(a, received=b['received']),
                    dict(a, released=None), dict(a, designation='different-object')]:
        assert object_at([changed], cutoff) is None
    assert object_at([a, dict(b, designation='different-object')], b['received']) == a
    assert object_at([], cutoff) is None
    assert all('altitude' not in r and 'azimuth' not in r for r in solutions)
    print('PASS availability route integrity, negative tables, object identity and immutable cutoff')
