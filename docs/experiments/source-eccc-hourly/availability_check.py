"""Offline availability extension, all decision records are synthetic."""
import csv
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = list(KEY) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']
PURPOSES = {'GeoMet climate-stations': 'station discovery',
            'GeoMet climate-hourly': 'historical observation labels',
            'Historical Climate CSV/XML': 'historical observation labels',
            'synthetic local cache': 'synthetic cutoff regression'}


def validate(original, rows):
    def keys(items):
        result = [tuple(r[k] for k in KEY) for r in items]
        if len(result) != len(set(result)):
            raise ValueError('duplicate route')
        return set(result)
    if keys(original) != keys(rows):
        raise ValueError('coverage differs')
    for r in rows:
        if set(r) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in r.values()):
            raise ValueError('empty or extra field')
        if r['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('disposition')
        if r['purpose'] != PURPOSES[r['route']]:
            raise ValueError('wrong purpose')
        datetime.strptime(r['checked_utc'], '%Y-%m-%d')


def context(select, rows, cutoff, station):
    instant = datetime.fromisoformat(cutoff.replace('Z', '+00:00'))
    eligible = [r for r in rows if r['station'] == station and
                timedelta(0) <= instant - datetime.fromisoformat(r['valid'].replace('Z', '+00:00')) <= timedelta(hours=2)]
    return select(eligible, cutoff)


def check(select, fixture):
    original = list(csv.DictReader((HERE / 'routes.csv').open()))
    with (HERE / 'dispositions.csv').open() as stream:
        reader = csv.DictReader(stream)
        assert reader.fieldnames == HEADER
        rows = list(reader)
    validate(original, rows)
    validate(original, list(reversed(rows)))
    invalid = [rows[:-1], rows + [rows[0]]]
    for field, value in [('disposition', 'Ready'), ('purpose', 'forecast'), ('evidence', ' '),
                         ('checked_utc', 'yesterday'), ('access', 'paid'), ('extra', 'unexpected')]:
        changed = deepcopy(rows)
        changed[0][field] = value
        invalid.append(changed)
    for changed in invalid:
        try:
            validate(original, changed)
        except ValueError:
            pass
        else:
            raise AssertionError('bad table accepted')
    try:
        validate(original + [original[0]], rows)
    except ValueError:
        pass
    else:
        raise AssertionError('duplicate original accepted')
    cutoff = fixture['decision']
    a, b, c = [dict(r, station='8403505', valid='2027-01-09T23:00:00Z') for r in fixture['versions']]
    assert context(select, [a], cutoff, '8403505') == a
    assert context(select, [b, a], cutoff, '8403505') == a
    assert context(select, [a, b], b['received'], '8403505') == b
    assert context(select, [a, b], cutoff, 'unverified-Whitbourne') is None
    for bad in [b, c, dict(a, received=None), dict(a, station='8401000'),
                dict(a, valid='2027-01-09T20:00:00Z'), dict(a, valid='2027-01-10T02:00:00Z')]:
        assert context(select, [bad], cutoff, '8403505') is None
    print('PASS availability route integrity and station/age/receipt exclusions')
