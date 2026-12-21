"""Synthetic edition availability and recommendation integrity. No network."""
import csv
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = list(KEY) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']
EXPECTED = {'CDS point': 'Historical only', 'CDS grid': 'Historical only',
            'NCAR mirror': 'Deferred', 'legacy mirror': 'Rejected'}


def validate(original, proposed):
    def keys(rows):
        values = [tuple(r[k] for k in KEY) for r in rows]
        if len(values) != len(set(values)):
            raise ValueError('duplicate identity')
        return set(values)
    if keys(original) != keys(proposed):
        raise ValueError('coverage')
    for r in proposed:
        if set(r) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in r.values()):
            raise ValueError('blank or extra field')
        if r['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('disposition')
        if r['disposition'] != EXPECTED[r['route']] or r['purpose'] != 'maintained historical context backfill':
            raise ValueError('unsupported recommendation')


def context(select, rows, cutoff, required):
    eligible = select(rows, cutoff, 'context')
    result = []
    for site, valid in sorted(required):
        candidates = [r for r in eligible if r['site'] == site and r['valid'] == valid and r['role'] == 'reanalysis']
        if not candidates:
            return []
        result.append(max(candidates, key=lambda r: r['revision']))
    return result


def check(select):
    original = list(csv.DictReader((ROOT / 'routes.csv').open()))
    with (ROOT / 'dispositions.csv').open() as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == HEADER
        proposed = list(reader)
    validate(original, proposed)
    validate(original, list(reversed(proposed)))
    invalid = [proposed[:-1], proposed + [proposed[0]]]
    for field, value in [('disposition', 'Ready'), ('disposition', 'Keep'), ('purpose', 'forecast'), ('evidence', ''), ('access', 'anonymous'), ('extra', 'x')]:
        changed = deepcopy(proposed)
        changed[0][field] = value
        invalid.append(changed)
    for rows in invalid:
        try:
            validate(original, rows)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid table accepted')
    cutoff = '2027-01-10T00:00:00Z'
    early = [dict(site=s, valid='2027-01-01T02:00:00Z', received='2027-01-09T23:50:00Z',
                  role='reanalysis', value=.4, edition='provisional', revision=1)
             for s in ('St Johns', 'Whitbourne')]
    required = {(r['site'], r['valid']) for r in early}
    late = [dict(r, received='2027-01-10T00:10:00Z', revision=2, edition='final', value=.6) for r in early]
    assert context(select, early, cutoff, required) == early
    assert context(select, early + late, cutoff, required) == early
    assert context(select, late + early, late[0]['received'], required) == late
    for change in ({'received': None}, {'received': late[0]['received']}, {'site': 'other'}, {'valid': '2027-01-10T02:00:00Z'}, {'role': 'forecast'}):
        assert context(select, [dict(r, **change) for r in early], cutoff, required) == []
    assert select(early, cutoff, 'forecast') == []
    assert select([dict(r, valid='2027-01-10T02:00:00Z') for r in early], cutoff, 'forecast') == []
    print('PASS availability route integrity and two-site edition replay')
