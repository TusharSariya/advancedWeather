"""Offline synthetic availability and recommendation integrity."""
import csv
from copy import deepcopy
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = list(KEY) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']
PURPOSE = {'HTTPS': 'historical numerical forecasts', 'AMQP': 'new FireWork delivery',
           'display': 'numeric concentration from display colours', 'local': 'synthetic offline replay'}


def validate(original, rows):
    def keys(items):
        result = [tuple(r[k] for k in KEY) for r in items]
        if len(set(result)) != len(result):
            raise ValueError('duplicate')
        return set(result)
    if keys(original) != keys(rows):
        raise ValueError('coverage')
    for row in rows:
        if set(row) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in row.values()):
            raise ValueError('blank or malformed')
        if row['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('disposition')
        if row['purpose'] != PURPOSE[row['route']]:
            raise ValueError('purpose')
        if row['route'] == 'display' and row['disposition'] != 'Rejected':
            raise ValueError('image is not concentration')
        if row['route'] in ('HTTPS', 'AMQP') and row['disposition'] == 'Keep':
            raise ValueError('retired standalone feed')


def check(choose, stamp, record):
    original = list(csv.DictReader((ROOT/'routes.csv').open()))
    with (ROOT/'dispositions.csv').open() as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == HEADER
        rows = list(reader)
    validate(original, rows)
    validate(list(reversed(original)), list(reversed(rows)))
    bad = [rows[:-1], rows + [rows[0]]]
    for route, field, value in [('HTTPS', 'disposition', 'Ready'), ('HTTPS', 'evidence', ''),
                                ('display', 'purpose', 'historical numerical forecasts'),
                                ('display', 'disposition', 'Keep'), ('HTTPS', 'disposition', 'Keep')]:
        altered = deepcopy(rows)
        next(row for row in altered if row['route'] == route)[field] = value
        bad.append(altered)
    for table in bad:
        try:
            validate(original, table)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid table accepted')

    cutoff = '2027-01-10T00:00:00Z'
    target = '2027-01-10T02:00:00Z'
    early = [dict(record, site=s, run='2027-01-09T12:00:00Z', lead=14,
                  product='synthetic-total-pm25', complete=True)
             for s in ('St Johns', 'Whitbourne')]

    def replay(candidates, decision):
        result = []
        for site in ('St Johns', 'Whitbourne'):
            compatible = [r for r in candidates if r['site'] == site and r['valid'] == target
                          and r['product'] == 'synthetic-total-pm25' and r['complete']
                          and 0 <= r['lead'] <= 72 and stamp(r['run']) <= stamp(decision)
                          and stamp(r['run']) + timedelta(hours=r['lead']) == stamp(target)]
            selected = choose(compatible, decision)
            if selected is None:
                return []
            result.append(selected)
        return result

    late = [dict(r, revision=2, received='2027-01-10T00:10:00Z', value=30) for r in early]
    assert replay(early, cutoff) == early
    assert replay(early + late, cutoff) == early
    assert replay(list(reversed(early + late)), cutoff) == early
    assert replay(early + late, '2027-01-10T00:10:00Z') == late
    for change in [dict(received=None), dict(received='2027-01-10T00:10:00Z'),
                   dict(site='wrong'), dict(valid='2027-01-10T03:00:00Z'),
                   dict(run='2027-01-01T12:00:00Z', lead=206), dict(complete=False),
                   dict(product='difference-pm25'), dict(level='column')]:
        assert replay([dict(r, **change) for r in early], cutoff) == []
    assert replay(early[:1], cutoff) == []
    print('PASS availability: four routes, negative tables, two sites, stale and late rejection')
