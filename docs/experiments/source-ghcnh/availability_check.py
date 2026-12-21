"""Synthetic observation-context checks, not an operational NOAA adapter."""
import csv
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path

D = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = (*KEY, 'disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence')
ALLOWED = {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}
PURPOSE = {
    'bulk-psv': 'historical station labels',
    'bulk-parquet': 'historical station labels',
    'isd-full': 'historical station labels',
    'search-order': 'station discovery',
    'access-data': 'hourly subsets', 'cdo': 'hourly subsets',
    'isd-lite-summary': 'hourly visibility quality substitution',
    'local': 'synthetic replay gates',
}


def validate(original, proposed):
    def keys(rows):
        result = [tuple(r[k] for k in KEY) for r in rows]
        if len(result) != len(set(result)):
            raise ValueError('duplicate route')
        return set(result)
    if keys(original) != keys(proposed):
        raise ValueError('missing or extra route')
    for r in proposed:
        if set(r) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in r.values()):
            raise ValueError('blank or extra field')
        if r['disposition'] not in ALLOWED or r['purpose'] != PURPOSE[r['route']]:
            raise ValueError('invalid recommendation or purpose')
        datetime.strptime(r['checked_utc'], '%Y-%m-%d')
        if r['route'] == 'isd-lite-summary' and r['disposition'] != 'Rejected':
            raise ValueError('summary cannot replace native quality')


def context(rows, cutoff, sites, select):
    """Two-hour freshness and explicit revision order are synthetic policies."""
    now = datetime.fromisoformat(cutoff)
    eligible = [r for r in rows if r['site'] in sites
                and now - timedelta(hours=2) <= datetime.fromisoformat(r['valid']) <= now
                and select([r], cutoff)]
    chosen = {}
    for r in eligible:
        key = (r['site'], r['valid'], r['report'])
        if key not in chosen or r['revision'] > chosen[key]['revision']:
            chosen[key] = r
    if {r['site'] for r in chosen.values()} != sites:
        return []
    return sorted(chosen.values(), key=lambda r: r['site'])


def check(select, base, cutoff):
    original = list(csv.DictReader((D / 'routes.csv').open()))
    with (D / 'dispositions.csv').open() as f:
        reader = csv.DictReader(f)
        assert tuple(reader.fieldnames) == HEADER
        proposed = list(reader)
    validate(original, proposed)
    validate(list(reversed(original)), list(reversed(proposed)))
    invalid = [proposed[:-1], proposed + [proposed[0]]]
    for field, value in [('disposition', 'Ready'), ('purpose', 'forecast'),
                         ('evidence', ' '), ('checked_utc', 'yesterday'),
                         ('access', 'invented'), ('extra', 'column')]:
        changed = deepcopy(proposed)
        changed[0][field] = value
        invalid.append(changed)
    changed = deepcopy(proposed)
    next(r for r in changed if r['route'] == 'isd-lite-summary')['disposition'] = 'Fallback'
    invalid.append(changed)
    for rows in invalid:
        try:
            validate(original, rows)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid table accepted')
    try:
        validate(original + [original[0]], proposed)
    except ValueError:
        pass
    else:
        raise AssertionError('duplicate original accepted')

    sites = {"St John's", 'Whitbourne'}
    early = [dict(base, site=s, revision=1) for s in sorted(sites)]
    assert context(early, cutoff, sites, select) == early
    late = [dict(r, visibility='8000', revision=2,
                 received='2027-01-10T00:10:00+00:00') for r in early]
    assert context(early + late, cutoff, sites, select) == early
    assert context(early + late, '2027-01-10T00:10:00+00:00', sites, select) == late
    assert context(list(reversed(late + early)), cutoff, sites, select) == early
    for field, value in [('received', ''), ('received', '2027-01-10T00:10:00+00:00'),
                         ('valid', '2027-01-08T23:00:00+00:00'),
                         ('valid', '2027-01-10T02:00:00+00:00'),
                         ('site', 'unmatched'), ('verified', 'no'), ('quality', '2')]:
        changed = deepcopy(early)
        changed[0][field] = value
        assert context(changed, cutoff, sites, select) == [], (field, value)
    print('PASS availability route integrity and two-site receipt/revision/identity/freshness gates')
