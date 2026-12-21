"""Offline contextual edition selection, never a forecast."""
import csv
from copy import deepcopy
from datetime import datetime
from pathlib import Path

P = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = list(KEY) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']
PURPOSE = {'monthly': 'monthly context', 'annual': 'annual context',
           'programmatic': 'automated context', 'query': 'point context'}


def validate(original, rows):
    def keys(data):
        result = [tuple(r[k] for k in KEY) for r in data]
        if len(result) != len(set(result)):
            raise ValueError('duplicate route')
        return set(result)
    if keys(original) != keys(rows):
        raise ValueError('route coverage')
    for r in rows:
        if set(r) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in r.values()):
            raise ValueError('missing evidence or invalid shape')
        if r['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('disposition')
        if r['purpose'] != PURPOSE[r['route']]:
            raise ValueError('wrong temporal purpose')
        datetime.strptime(r['checked_utc'], '%Y-%m-%d')


def select(records, cutoff, period, sites):
    eligible = []
    for version in records:
        if set(version) != sites:
            continue
        if any(r['period'] != period or not r['edition'].startswith('synthetic-monthly-')
               or r['received_at'] is None
               or datetime.fromisoformat(r['received_at']) > datetime.fromisoformat(cutoff)
               for r in version.values()):
            continue
        eligible.append(version)
    return max(eligible, key=lambda v: max(r['received_at'] for r in v.values()), default=None)


def check(read):
    original = list(csv.DictReader((P / 'routes.csv').open()))
    with (P / 'dispositions.csv').open() as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == HEADER
        rows = list(reader)
    validate(original, rows)
    validate(original, list(reversed(rows)))
    invalid = [rows[:-1], rows + [rows[0]]]
    for field, value in [('disposition', 'Ready'), ('purpose', 'tonight forecast'),
                         ('evidence', ''), ('checked_utc', 'unknown')]:
        changed = deepcopy(rows)
        next(r for r in changed if r['route'] == 'monthly')[field] = value
        invalid.append(changed)
    for changed in invalid:
        try:
            validate(original, changed)
        except ValueError:
            pass
        else:
            raise AssertionError('bad recommendation accepted')
    import json
    r = json.loads((P / 'fixture.json').read_text())
    sites = {'St Johns', 'Whitbourne'}
    early = {'St Johns': r, 'Whitbourne': dict(r, longitude=-53.55, latitude=47.42)}
    cutoff = '2027-01-10T00:00:00Z'
    assert select([early], cutoff, '2026-12', sites) == early
    late = {s: dict(v, received_at='2027-01-10T00:10:00Z', avg_rade9h=9) for s, v in early.items()}
    assert select([early, late], cutoff, '2026-12', sites) == early
    assert select([early, late], '2027-01-10T00:10:00Z', '2026-12', sites) == late
    for changes in ({'received_at': None}, {'received_at': '2027-01-10T00:10:00Z'},
                    {'period': '2025-12'}, {'period': '2026', 'edition': 'synthetic-annual-v2.2'}):
        bad = {s: dict(v, **changes) for s, v in early.items()}
        assert select([bad], cutoff, '2026-12', sites) is None
    assert select([{'St Johns': r}], cutoff, '2026-12', sites) is None
    assert select([{'wrong site': r, 'Whitbourne': r}], cutoff, '2026-12', sites) is None
    for pixel in early.values():
        assert read(pixel, cutoff)['count'] == 10
        assert read(dict(pixel, cf_cvg=0), cutoff)['radiance'] is None
    print('PASS availability route integrity and two-site monthly replay')
