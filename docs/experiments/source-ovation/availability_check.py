"""Synthetic OVATION purpose and receipt checks, no provider requests."""
import csv
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = list(KEY) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']
PURPOSE = {'latest JSON': 'near-term numerical context', 'rendered map': 'human context only',
           'retained snapshot': 'receipt-backed replay', 'local fixture': 'offline policy checks'}


def validate(original, rows):
    def keys(items):
        result = [tuple(r[k] for k in KEY) for r in items]
        if len(set(result)) != len(result):
            raise ValueError('duplicate route')
        return set(result)
    if keys(original) != keys(rows):
        raise ValueError('route coverage')
    for row in rows:
        if set(row) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in row.values()):
            raise ValueError('incomplete recommendation')
        if row['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('disposition')
        if row['purpose'] != PURPOSE[row['route']]:
            raise ValueError('product purpose mismatch')


def check(select, records, cutoff, ready):
    original = list(csv.DictReader((ROOT / 'routes.csv').open()))
    rows = list(csv.DictReader((ROOT / 'dispositions.csv').open()))
    validate(original, rows)
    validate(original, list(reversed(rows)))
    bad = [rows[:-1], rows + [rows[0]]]
    for field, value in [('purpose', 'calibrated visual probability'), ('disposition', 'Approved'),
                         ('evidence', ''), ('access', 'invented')]:
        changed = deepcopy(rows)
        next(r for r in changed if r['route'] == 'rendered map')[field] = value
        bad.append(changed)
    for changed in bad:
        try:
            validate(original, changed)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid recommendations accepted')

    # Thin purpose gate around the original receipt/expiration selector.
    def for_site(candidates, decision, setup, site):
        eligible = [r for r in candidates if r.get('site') == site and r['mode'] == 'solar-wind']
        return select(eligible, decision, setup)

    for site in ('St Johns', 'Whitbourne'):
        versions = [dict(r, site=site, mode='solar-wind') for r in records]
        assert for_site(versions, cutoff, ready, site)['id'] == 'A'
        assert for_site(versions, cutoff, '2027-01-10T02:00:00+00:00', site) is None
        assert for_site(versions, '2027-01-10T00:10:00+00:00', ready, site)['id'] == 'B'
        assert for_site(versions, cutoff, ready, site)['id'] == 'A'
        for change in ({'received': None}, {'received': '2027-01-10T00:10:00+00:00'},
                       {'mode': 'Kp'}, {'mode': None}, {'kind': 'image'}, {'site': 'wrong site'}):
            assert for_site([dict(versions[0], **change)], cutoff, ready, site) is None
    print('PASS availability route integrity, two-site purpose, 02:00 exclusion and immutable cutoff')
