"""Offline GOES route review and synthetic two-site context replay."""
import csv
from copy import deepcopy
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = (*KEY, 'disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence')
PURPOSE = {'cloud': 'native observation context', 'ncei': 'retrospective observation comparison',
           'star': 'human image inspection', 'mirror': 'unverified duplicate transport'}


def validate(original, proposed):
    def keys(rows):
        result = [tuple(r[k] for k in KEY) for r in rows]
        if len(result) != len(set(result)):
            raise ValueError('duplicate identity')
        return set(result)
    if keys(original) != keys(proposed):
        raise ValueError('coverage')
    for row in proposed:
        if set(row) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in row.values()):
            raise ValueError('blank or malformed evidence')
        if row['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('disposition')
        if row['purpose'] != PURPOSE[row['route']]:
            raise ValueError('product purpose changed')


def check(select, stamp, record):
    original = list(csv.DictReader((ROOT / 'routes.csv').open()))
    with (ROOT / 'dispositions.csv').open() as stream:
        reader = csv.DictReader(stream)
        assert tuple(reader.fieldnames) == HEADER
        proposed = list(reader)
    validate(original, proposed)
    validate(original[::-1], proposed[::-1])
    invalid = [proposed[:-1], proposed + [proposed[0]]]
    for field, value in [('evidence', ''), ('disposition', 'Operational'),
                         ('purpose', 'future forecast'), ('access', 'invented'),
                         ('checked_utc', ' '), (None, ['extra'])]:
        bad = deepcopy(proposed)
        bad[0][field] = value
        invalid.append(bad)
    for bad in invalid:
        try:
            validate(original, bad)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid table accepted')

    def context(rows, cutoff):
        valid = [r for r in select(rows, cutoff, 'radiance')
                 if r['platform'] == 'G19' and r['band'] == 'C13'
                 and r['product'] == 'ABI-L1b-RadF'
                 and set(r['sites']) == {'St Johns', 'Whitbourne'}
                 and timedelta(0) <= stamp(cutoff)-stamp(r['scan']) <= timedelta(minutes=20)]
        return max(valid, key=lambda r: stamp(r['received'])) if valid else None

    early = dict(record, sites=['St Johns', 'Whitbourne'])
    cutoff = '2027-01-10T00:00:00Z'
    late = dict(early, version='fixture-v2', content='fixture-b',
                received='2027-01-10T00:10:00Z')
    assert context([early], cutoff) == early
    assert context([early, late], cutoff) == early
    assert context([late, early], cutoff) == early
    assert context([early, late], late['received']) == late
    for change in [dict(received=None), dict(received=late['received']),
                   dict(platform='G16'), dict(band='C14'), dict(role='RGB'),
                   dict(sites=['St Johns']), dict(scan='2027-01-09T23:00:00Z'),
                   dict(scan='2027-01-10T00:01:00Z')]:
        assert context([dict(early, **change)], cutoff) is None
    assert context([early], '2027-01-10T02:00:00Z') is None
    print('PASS route integrity and two-site GOES observation availability')
