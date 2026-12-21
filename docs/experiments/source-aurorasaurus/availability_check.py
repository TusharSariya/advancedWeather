"""Synthetic context eligibility, never a provider adapter."""
import csv
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = list(KEY) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']
PURPOSE = {'website': 'automated recent context',
           'collaborator-api': 'authorized report ingestion',
           'curated-csv': 'retrospective observation labels',
           'local-cache': 'received observation replay'}


def validate(original, proposed):
    def keys(rows):
        result = [tuple(r[k] for k in KEY) for r in rows]
        if len(result) != len(set(result)):
            raise ValueError('duplicate route')
        return set(result)
    if keys(original) != keys(proposed):
        raise ValueError('coverage mismatch')
    for row in proposed:
        if set(row) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in row.values()):
            raise ValueError('incomplete evidence')
        if row['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('invalid disposition')
        if row['purpose'] != PURPOSE[row['route']]:
            raise ValueError('invented forecast purpose')
        datetime.strptime(row['checked_utc'], '%Y-%m-%d')


def context(rows, cutoff, sites, forecast=False):
    if forecast:
        return []
    clock = datetime.fromisoformat(cutoff.replace('Z', '+00:00'))
    selected = {}
    for row in rows:
        if not row['received'] or type(row['see_aurora']) is not bool:
            continue
        received = datetime.fromisoformat(row['received'].replace('Z', '+00:00'))
        end = datetime.fromisoformat(row['time_end'].replace('Z', '+00:00'))
        if received > clock or not timedelta(0) <= clock - end <= timedelta(minutes=60):
            continue
        if (row['st_x'], row['st_y']) not in sites:
            continue
        key = (row['edition'], row['id'])
        if key not in selected or row['received'] > selected[key]['received']:
            selected[key] = row
    return sorted(selected.values(), key=lambda r: (r['edition'], r['id']))


def check(rows):
    with (ROOT / 'routes.csv').open() as f:
        original = list(csv.DictReader(f))
    with (ROOT / 'dispositions.csv').open() as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == HEADER
        proposed = list(reader)
    validate(original, proposed)
    validate(original, proposed[::-1])
    invalid = [proposed[:-1], proposed + [proposed[0]]]
    for field, value in [('disposition', 'Ready'), ('purpose', 'future forecast'),
                         ('evidence', ''), ('checked_utc', 'unknown'), ('extra', 'x')]:
        changed = deepcopy(proposed)
        next(r for r in changed if r['route'] == 'curated-csv')[field] = value
        invalid.append(changed)
    for candidate in invalid:
        try:
            validate(original, candidate)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid table accepted')
    cutoff = '2027-01-10T00:00:00Z'
    sites = {(-52.71, 47.56), (-53.55, 47.42)}
    assert context(rows, cutoff, sites) == rows
    assert context(rows + rows, cutoff, sites) == rows
    late = [dict(r, received='2027-01-10T00:10:00Z', see_aurora=not r['see_aurora']) for r in rows]
    assert context(rows + late, cutoff, sites) == rows
    assert context(late + rows, '2027-01-10T00:20:00Z', sites) == late
    assert context(rows, cutoff, sites, forecast=True) == []
    for change in [{'received': None}, {'received': '2027-01-10T00:10:00Z'},
                   {'st_x': 0}, {'time_end': '2027-01-09T20:00:00Z'}]:
        assert context([dict(r, **change) for r in rows], cutoff, sites) == []
    assert context([], cutoff, sites) == []
    print('PASS availability route integrity, context clocks, revisions, sites and future-use rejection')
