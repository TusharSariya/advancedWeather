"""Synthetic observation replay and route recommendation checks."""
import csv
from copy import deepcopy
from pathlib import Path

P = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = list(KEY) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']
ALLOWED = {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}


def validate(original, rows):
    def keys(items):
        result = [tuple(r[k] for k in KEY) for r in items]
        if len(result) != len(set(result)):
            raise ValueError('duplicate route')
        return set(result)
    if keys(original) != keys(rows):
        raise ValueError('coverage differs')
    for row in rows:
        if set(row) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in row.values()):
            raise ValueError('missing evidence')
        if row['disposition'] not in ALLOWED:
            raise ValueError('invalid disposition')
        if row['route'] == 'Hosted subset' and row['disposition'] != 'Deferred':
            raise ValueError('subset compatibility unproven')
        if row['route'] == 'Legacy collection' and row['disposition'] != 'Historical only':
            raise ValueError('legacy current coverage unproven')


def select(records, cutoff, read_cell):
    result = {}
    for site in ('St Johns', 'Whitbourne'):
        eligible = [r for r in records if r.get('site') == site
                    and r['product'] == 'MOD10C1' and r['collection'] == '007'
                    and r['acquired'] == '2027-01-09' and read_cell(r, cutoff) is not None]
        if not eligible:
            return {}
        chosen = max(eligible, key=lambda r: r['revision'])
        result[site] = read_cell(chosen, cutoff)
    return result


def check(read_cell, fixture):
    original = list(csv.DictReader((P/'routes.csv').open()))
    with (P/'dispositions.csv').open() as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == HEADER
        rows = list(reader)
    validate(original, rows)
    validate(original, list(reversed(rows)))
    bad = [rows[:-1], rows + [rows[0]]]
    for route, field, value in [('Hosted subset', 'disposition', 'Keep'),
                                ('Legacy collection', 'disposition', 'Fallback'),
                                ('CMR discovery', 'disposition', 'Ready'),
                                ('CMR discovery', 'evidence', '')]:
        copy = deepcopy(rows)
        next(r for r in copy if r['route'] == route)[field] = value
        bad.append(copy)
    for case in bad:
        try:
            validate(original, case)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid table accepted')
    cutoff = '2027-01-10T00:00:00Z'
    early = [dict(fixture, site=s, revision=1) for s in ('St Johns', 'Whitbourne')]
    expected = {s: {'fraction': .4, 'acquired': '2027-01-09'} for s in ('St Johns', 'Whitbourne')}
    assert select(early, cutoff, read_cell) == expected
    late = [dict(r, revision=2, received='2027-01-10T00:10:00Z', Day_CMG_Snow_Cover=60) for r in early]
    assert select(early + late, cutoff, read_cell) == expected
    assert all(r['fraction'] == .6 for r in select(early + late, '2027-01-10T00:10:00Z', read_cell).values())
    for changes in ({'received': None}, {'received': '2027-01-10T00:10:00Z'},
                    {'collection': '061'}, {'site': 'Other'}, {'gap_filled': True},
                    {'acquired': '2027-01-08'}, {'Day_CMG_Snow_Cover': 250}):
        assert select([dict(r, **changes) for r in early], cutoff, read_cell) == {}
    assert select(early[:1], cutoff, read_cell) == {}
    print('PASS route integrity and two-site dated observation revision replay')
