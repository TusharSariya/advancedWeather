"""Offline recommendations and identity-scoped synthetic replay."""
import csv
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).parent
HEADER = 'source,route,product_version,access,disposition,purpose,reconsideration,checked_utc,evidence'.split(',')
KEY = HEADER[:4]
EXPECTED = {
    'manual': ('Keep', 'planning assumptions'),
    'device-export': ('Deferred', 'movement corroboration'),
    'retained-record': ('Fallback', 'same plan replay'),
}


def validate(original, rows):
    def keys(items):
        values = [tuple(row[k] for k in KEY) for row in items]
        if len(values) != len(set(values)):
            raise ValueError('duplicate identity')
        return set(values)
    if keys(original) != keys(rows):
        raise ValueError('coverage mismatch')
    for row in rows:
        if set(row) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in row.values()):
            raise ValueError('incomplete recommendation')
        if row['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('invalid disposition')
        if (row['disposition'], row['purpose']) != EXPECTED[row['route']]:
            raise ValueError('unsupported route purpose')
        if row['checked_utc'] != '2026-12-21':
            raise ValueError('review date mismatch')


def scoped(rows, cutoff, requested, select):
    identity = ('trip', 'site', 'start_utc', 'version')
    return select([r for r in rows if all(r[k] == requested[k] for k in identity)], cutoff)


def check(record, select, ready):
    with (ROOT / 'routes.csv').open(newline='') as stream:
        original = list(csv.DictReader(stream))
    with (ROOT / 'dispositions.csv').open(newline='') as stream:
        reader = csv.DictReader(stream)
        assert reader.fieldnames == HEADER
        rows = list(reader)
    validate(original, rows)
    validate(original, list(reversed(rows)))
    invalid = [rows[:-1], rows + [rows[0]]]
    for field, value in [('disposition', 'Ready'), ('disposition', 'Keep'),
                         ('purpose', 'weather forecast'), ('evidence', ' '),
                         ('checked_utc', ''), ('access', 'remote'), (None, ['extra'])]:
        changed = deepcopy(rows)
        next(row for row in changed if row['route'] == 'device-export')[field] = value
        invalid.append(changed)
    for bad in invalid:
        try:
            validate(original, bad)
        except ValueError:
            pass
        else:
            raise AssertionError('bad recommendation accepted')
    cutoff = '2027-01-10T00:00:00Z'
    coast = deepcopy(record)
    coast['site'] = 'fictional-coast'
    coast['predicted']['drive_min'] = 30
    assert ready(coast) == '2027-01-09T21:15:00-03:30'
    for requested in (record, coast):
        early = deepcopy(requested)
        late = dict(early, revision=2, received_utc='2027-01-10T00:10:00Z')
        assert scoped([early, late], cutoff, requested, select) == early
        assert scoped([early, late], late['received_utc'], requested, select) == late
        for receipt in (None, late['received_utc']):
            assert scoped([dict(early, received_utc=receipt)], cutoff, requested, select) is None
        for field, value in [('site', 'fictional-other'), ('trip', 'fictional-trip-B'),
                             ('start_utc', '2027-01-09T00:00:00Z'), ('version', 'synthetic-2')]:
            assert scoped([dict(early, **{field: value})], cutoff, requested, select) is None
        actual = deepcopy(early)
        actual['actual']['drive_min'] = 1
        assert ready(actual) == ready(early)
    print('PASS availability recommendations and two-site identity-scoped replay')
