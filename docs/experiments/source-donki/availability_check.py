"""Synthetic Earth-arrival context gate and route integrity, not an adapter."""
import csv
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = (*KEY, 'disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence')
PURPOSES = dict(events='event identity', notifications='issued context',
                simulations='Earth arrival context', scoreboard='community arrival comparison',
                legacy='migration parity', retained='receipt-proven replay')


def validate(original, rows):
    def keys(items):
        result = [tuple(r[k] for k in KEY) for r in items]
        if len(result) != len(set(result)):
            raise ValueError('duplicate identity')
        return set(result)
    if keys(original) != keys(rows):
        raise ValueError('coverage')
    for r in rows:
        if set(r) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in r.values()):
            raise ValueError('blank or extra field')
        if r['disposition'] not in {'Keep', 'Deferred', 'Rejected', 'Fallback', 'Historical only'}:
            raise ValueError('disposition')
        if r['purpose'] != PURPOSES[r['route']] or r['checked_utc'] != '2026-12-21':
            raise ValueError('purpose or date')


def check(select, early, late):
    original = list(csv.DictReader((ROOT/'routes.csv').open()))
    rows = list(csv.DictReader((ROOT/'dispositions.csv').open()))
    validate(original, rows)
    validate(original, rows[::-1])
    bad = [rows[:-1], rows + [rows[0]]]
    for field, value in [('purpose', 'local visibility'), ('disposition', 'Ready'),
                         ('evidence', ''), ('access', 'paid'), ('checked_utc', '')]:
        changed = deepcopy(rows)
        next(r for r in changed if r['route'] == 'simulations')[field] = value
        bad.append(changed)
    for changed in bad:
        try:
            validate(original, changed)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid table accepted')

    cutoff = '2027-01-10T00:00:00Z'
    target = '2027-01-10T02:00:00Z'
    def gate(records, decision):
        eligible = [r for r in records if r['event']['activityID'] == 'synthetic-CME-A'
                    and r['location'] == 'Earth' and r['kind'] == 'prediction'
                    and r['start'] <= target <= r['end']]
        return select(eligible, decision)
    a = dict(early, location='Earth', kind='prediction',
             start='2027-01-10T01:00:00Z', end='2027-01-10T03:00:00Z')
    b = dict(a, **late)
    for site in ('St Johns', 'Whitbourne'):
        assert gate([a, b], cutoff) == a, site
        assert gate([b, a], '2027-01-10T00:10:00Z') == b, site
    for change in ({'received': None}, {'received': late['received']},
                   {'location': 'Mars'}, {'kind': 'observation'},
                   {'end': '2027-01-10T01:00:00Z'},
                   {'event': dict(a['event'], activityID='other')}):
        assert gate([dict(a, **change)], cutoff) is None
    assert gate([a, b], cutoff) == a
    print('PASS availability route parity, negative tables, Earth identity and target gate')
