"""Offline static-edition recommendations and identity checks."""
import csv
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = list(KEY) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']
ALLOWED = {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}


def validate(original, rows):
    def keys(items):
        values = [tuple(r[k] for k in KEY) for r in items]
        if len(set(values)) != len(values):
            raise ValueError('duplicate')
        return set(values)
    if keys(original) != keys(rows):
        raise ValueError('coverage')
    for row in rows:
        if set(row) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in row.values()):
            raise ValueError('blank or malformed')
        if row['disposition'] not in ALLOWED or row['checked_utc'] != '2026-12-21':
            raise ValueError('review missing')
        if row['route'] == 'explorer' and row['disposition'] != 'Rejected':
            raise ValueError('unstable inspection promoted')
        if row['route'].startswith('mirrors-') and row['disposition'] != 'Deferred':
            raise ValueError('unverified mirror promoted')
        if row['purpose'] in {'forecast', 'clear horizon'}:
            raise ValueError('static context overclaimed')


def check(select, fixture):
    original = list(csv.DictReader((ROOT / 'routes.csv').open()))
    with (ROOT / 'dispositions.csv').open() as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == HEADER
        rows = list(reader)
    validate(original, rows)
    validate(original, rows[::-1])
    invalid = [rows[:-1], rows + [rows[0]]]
    for route, field, value in [('explorer', 'disposition', 'Keep'),
                               ('mirrors-free', 'disposition', 'Fallback'),
                               ('official-files', 'purpose', 'forecast'),
                               ('catalog', 'evidence', ''),
                               ('duckdb', 'disposition', 'Ready')]:
        changed = deepcopy(rows)
        next(r for r in changed if r['route'] == route)[field] = value
        invalid.append(changed)
    for sample in invalid:
        try:
            validate(original, sample)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid recommendation accepted')

    def context(records, cutoff, site, feature):
        return select([r for r in records if r.get('site') == site
                       and r['native']['id'] == feature and r.get('suitable') is True], cutoff)

    cutoff = fixture['decision']
    for site in fixture['sites']:
        early, late = deepcopy(fixture['records'])
        for r in (early, late):
            r.update(site=site, suitable=True)
            r['native']['id'] = 'synthetic-' + site
        feature = early['native']['id']
        assert context([early, late], cutoff, site, feature) == early
        assert context([late, early], cutoff, site, feature) == early
        assert context([early, late], '2027-01-10T00:10:00Z', site, feature) == late
        for field, value in [('received', None), ('received', late['received']),
                             ('complete', False), ('site', 'wrong-site'), ('suitable', False)]:
            bad = deepcopy(early)
            bad[field] = value
            assert context([bad], cutoff, site, feature) is None
        bad = deepcopy(early)
        bad['native']['id'] = 'wrong-feature'
        assert context([bad], cutoff, site, feature) is None
    print('PASS availability route integrity and synthetic two-site static identity/cutoffs')
