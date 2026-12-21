"""Offline static-edition replay and route integrity, no provider requests."""
import csv
from copy import deepcopy
from datetime import datetime
from pathlib import Path

P = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = list(KEY) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']
ALLOWED = {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}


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
            raise ValueError('missing field')
        if r['disposition'] not in ALLOWED:
            raise ValueError('disposition')
        datetime.strptime(r['checked_utc'], '%Y-%m-%d')
        if r['route'] == 'viewer-wms' and (r['disposition'] != 'Rejected' or r['purpose'] != 'numerical class ingestion'):
            raise ValueError('rendered classes are unsuitable')


def select(rows, cutoff, sites, interpret, use='historical context'):
    if use != 'historical context':
        return []
    chosen = []
    for site in sites:
        candidates = [r for r in rows if r['site'] == site
                      and r['edition'] == 'v200' and r['epoch'] == 2021
                      and r['band'] == 'Map' and r.get('complete') is True
                      and interpret(r, cutoff) is not None]
        if not candidates:
            return []
        chosen.append(max(candidates, key=lambda r: datetime.fromisoformat(r['first_received'])))
    return chosen


def check(interpret, fixture):
    with (P/'routes.csv').open() as f:
        original = list(csv.DictReader(f))
    with (P/'dispositions.csv').open() as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == HEADER
        proposed = list(reader)
    validate(original, proposed)
    validate(original, list(reversed(proposed)))
    invalid = [proposed[:-1], proposed + [proposed[0]]]
    for field, value in [('disposition', 'Ready'), ('evidence', ' '), ('checked_utc', 'yesterday'),
                         ('access', 'invented'), ('purpose', 'forecast'), ('disposition', 'Keep')]:
        changed = deepcopy(proposed)
        next(r for r in changed if r['route'] == 'viewer-wms')[field] = value
        invalid.append(changed)
    for table in invalid:
        try:
            validate(original, table)
        except ValueError:
            pass
        else:
            raise AssertionError('bad recommendation accepted')
    sites = [[-52.71, 47.56], [-53.55, 47.42]]
    early = [dict(fixture, site=site, complete=True) for site in sites]
    cutoff = '2027-01-10T00:00:00Z'
    def replay(rows, at=cutoff):
        return select(rows, at, sites, interpret)
    assert replay(early) == early
    late = [dict(r, class_code=20, first_received='2027-01-10T00:10:00Z') for r in early]
    assert replay(early + late) == early
    assert replay(early + late, '2027-01-10T00:10:00Z') == late
    for change in ({'first_received': None}, {'first_received': '2027-01-10T00:10:00Z'},
                   {'complete': False}, {'edition': 'v100'}, {'epoch': 2020},
                   {'band': 'RGB'}, {'site': [0, 0]}, {'class_code': 0}):
        assert replay([dict(r, **change) for r in early]) == []
    assert replay(early[:1]) == []
    assert select(early, cutoff, sites, interpret, use='current canopy height') == []
    print('PASS availability route coverage and two-site static revision replay')
