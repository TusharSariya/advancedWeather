"""Offline synthetic aviation availability checks. No provider requests."""
import csv
from copy import deepcopy
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = 'source route product_version access disposition purpose reconsideration checked_utc evidence'.split()
PURPOSE = {'station': 'airport observation and forecast context', 'bulk': 'bulk airport context', 'retained': 'receipt evidenced replay'}


def validate(original, proposed):
    def keys(rows):
        result = [tuple(r[k] for k in KEY) for r in rows]
        if len(result) != len(set(result)):
            raise ValueError('duplicate')
        return set(result)
    if keys(original) != keys(proposed):
        raise ValueError('coverage')
    for r in proposed:
        if set(r) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in r.values()):
            raise ValueError('empty or malformed row')
        if r['disposition'] not in {'Keep', 'Fallback', 'Historical only', 'Deferred', 'Rejected'}:
            raise ValueError('disposition')
        if r['purpose'] != PURPOSE[r['route']]:
            raise ValueError('product purpose')
        datetime.strptime(r['checked_utc'], '%Y-%m-%d')


def check(choose, fixture):
    original = list(csv.DictReader((ROOT / 'routes.csv').open()))
    proposed = list(csv.DictReader((ROOT / 'dispositions.csv').open()))
    validate(original, proposed)
    validate(original, list(reversed(proposed)))
    invalid = [proposed[:-1], proposed + proposed[:1]]
    for field, value in [('disposition', 'Ready'), ('purpose', 'site sky forecast'), ('evidence', ''), ('checked_utc', 'unknown'), ('access', 'paid')]:
        bad = deepcopy(proposed)
        bad[0][field] = value
        invalid.append(bad)
    for bad in invalid:
        try:
            validate(original, bad)
        except ValueError:
            pass
        else:
            raise AssertionError('bad recommendation accepted')

    cutoff = '2027-01-10T00:00:00Z'
    target = '2027-01-10T02:00:00Z'
    rows = [dict(r, issued='2027-01-09T23:40:00Z', start='2027-01-10T00:00:00Z', end='2027-01-10T06:00:00Z', complete=True) for r in fixture]
    def eligible(records, decision):
        filtered = [r for r in records if r['station'] == 'CYYT' and r['complete'] and r['issued'] <= decision and r['start'] <= target < r['end']]
        return choose(filtered, decision, 'forecast')
    assert eligible(rows, cutoff)['id'] == 'T1'
    assert eligible(list(reversed(rows)), cutoff)['id'] == 'T1'
    assert eligible(rows, '2027-01-10T00:10:00Z')['id'] == 'T2'
    assert eligible(rows, cutoff)['id'] == 'T1'
    for changes in [dict(received=None), dict(received='2027-01-10T00:10:00Z'), dict(station='Whitbourne'), dict(role='observation'), dict(complete=False), dict(end=target), dict(issued='2027-01-10T00:01:00Z')]:
        assert eligible([dict(rows[0], **changes)], cutoff) is None
    assert eligible(rows, cutoff)['ceiling'] is None
    assert eligible(rows, cutoff)['visibility']['comparison'] == '>'
    print('PASS availability: route integrity, negative tables, station/role/interval checks and immutable earlier replay')
