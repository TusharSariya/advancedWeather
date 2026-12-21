"""Synthetic observation replay and route checks. No network or dependencies."""
import csv
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = (*KEY, 'disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence')
PURPOSE = {'historical-zarr': 'historical satellite features',
           'hourly-zarr': 'recent satellite context',
           'local-cache': 'retained satellite context'}


def validate(original, rows):
    def keys(items):
        found = [tuple(r[k] for k in KEY) for r in items]
        if len(set(found)) != len(found):
            raise ValueError('duplicate route')
        return set(found)
    if keys(original) != keys(rows):
        raise ValueError('route coverage')
    for r in rows:
        if set(r) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in r.values()):
            raise ValueError('blank or extra field')
        if r['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('disposition')
        if r['purpose'] != PURPOSE[r['route']]:
            raise ValueError('observation purpose changed')
        datetime.strptime(r['checked_utc'], '%Y-%m-%d')


def stamp(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def replay(rows, cutoff, required):
    chosen = {}
    for r in rows:
        identity = (r['site'], r['time'], r['band'], r['product'])
        if identity not in required or not r['complete'] or r['received'] is None:
            continue
        if not stamp(r['time']) <= stamp(r['received']) <= stamp(cutoff):
            continue
        if stamp(cutoff) - stamp(r['time']) > timedelta(hours=2) or r['value'] is None:
            continue
        if identity not in chosen or stamp(r['received']) > stamp(chosen[identity]['received']):
            chosen[identity] = r
    return [chosen[k] for k in sorted(required)] if set(chosen) == required else []


def check():
    with (ROOT / 'routes.csv').open(newline='') as f:
        original = list(csv.DictReader(f))
    with (ROOT / 'dispositions.csv').open(newline='') as f:
        reader = csv.DictReader(f)
        assert tuple(reader.fieldnames) == HEADER
        rows = list(reader)
    validate(original, rows)
    validate(original, list(reversed(rows)))
    invalid = [rows[:-1], rows + [rows[0]]]
    for field, value in [('disposition', 'Ready'), ('purpose', 'forecast'), ('evidence', ' '),
                         ('checked_utc', 'yesterday'), ('access', 'anonymous'), (None, ['extra'])]:
        changed = deepcopy(rows)
        changed[0][field] = value
        invalid.append(changed)
    for bad in invalid:
        try:
            validate(original, bad)
        except ValueError:
            pass
        else:
            raise AssertionError('bad table accepted')
    early = [dict(site=site, time='2027-01-09T23:00:00Z', band='mosaic_11200_nm',
                  product='SatWeave 1', received='2027-01-09T23:55:00Z', complete=True,
                  value=250, revision=1) for site in ('St Johns', 'Whitbourne')]
    required = {(r['site'], r['time'], r['band'], r['product']) for r in early}
    cutoff = '2027-01-10T00:00:00Z'
    assert replay(early, cutoff, required) == early
    assert replay(list(reversed(early)), cutoff, required) == early
    assert not replay(early[:-1], cutoff, required)
    late = [dict(r, received='2027-01-10T00:10:00Z', revision=2, value=260) for r in early]
    assert replay(early + late, cutoff, required) == early
    assert replay(early + late, '2027-01-10T00:10:00Z', required) == late
    for field, value in [('received', None), ('received', '2027-01-10T00:10:00Z'),
                         ('site', 'wrong'), ('band', 'mosaic_509_nm'), ('product', 'other'),
                         ('complete', False), ('value', None)]:
        assert not replay([dict(r, **{field: value}) for r in early], cutoff, required)
    for time in ('2027-01-09T20:00:00Z', '2027-01-10T02:00:00Z'):
        changed = [dict(r, time=time) for r in early]
        changed_required = {(r['site'], r['time'], r['band'], r['product']) for r in changed}
        assert not replay(changed, cutoff, changed_required)
    print('PASS route integrity and two-site observation availability')
