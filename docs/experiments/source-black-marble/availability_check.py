"""Offline synthetic context replay and recommendation integrity."""
import csv
from copy import deepcopy
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = list(KEY) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']
EXPECTED = {'LAADS archive': ('Historical only', 'upward-radiance context'),
            'Earthdata search': ('Fallback', 'historical granule discovery'),
            'Subset services': ('Deferred', 'subset context')}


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
            raise ValueError('fields')
        if (r['disposition'], r['purpose']) != EXPECTED[r['route']]:
            raise ValueError('recommendation changes purpose')
        if r['checked_utc'] != '2026-12-21':
            raise ValueError('review date')


def select(records, cutoff, pixel):
    chosen = {}
    for r in records:
        if (r['product'] != 'VNP46A2.002' or r['qa'] != 0 or
                not 0 <= r['source_age_days'] <= 7 or
                datetime.fromisoformat(r['valid_at']) > datetime.fromisoformat(cutoff)):
            continue
        value = pixel(r, cutoff)
        if value is not None:
            previous = chosen.get(r['site'])
            if previous is None or r['revision_number'] > previous['revision_number']:
                chosen[r['site']] = r
    return chosen if set(chosen) == {'St Johns', 'Whitbourne'} else {}


def check(pixel, fixture):
    with (ROOT / 'routes.csv').open(newline='') as f:
        original = list(csv.DictReader(f))
    with (ROOT / 'dispositions.csv').open(newline='') as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == HEADER
        proposed = list(reader)
    validate(original, proposed)
    validate(original, proposed[::-1])
    bad = [proposed[:-1], proposed + [proposed[0]]]
    for field, value in [('disposition', 'Ready'), ('purpose', 'forecast'),
                         ('evidence', ' '), ('checked_utc', ''), ('extra', 'x')]:
        changed = deepcopy(proposed)
        next(r for r in changed if r['route'] == 'LAADS archive')[field] = value
        bad.append(changed)
    for rows in bad:
        try:
            validate(original, rows)
        except ValueError:
            pass
        else:
            raise AssertionError('bad recommendations accepted')
    cutoff = '2027-01-10T00:00:00Z'
    early = [dict(fixture, site=s, product='VNP46A2.002', qa=0, revision_number=1)
             for s in ('St Johns', 'Whitbourne')]
    baseline = select(early, cutoff, pixel)
    assert len(baseline) == 2
    late = [dict(r, received_at='2027-01-10T00:10:00Z', raw=30, revision_number=2) for r in early]
    assert select(early + late, cutoff, pixel) == baseline
    assert all(r['raw'] == 30 for r in select(early + late, '2027-01-10T00:10:00Z', pixel).values())
    for changes in ({'received_at': None}, {'received_at': '2027-01-10T00:10:00Z'},
                    {'product': 'VJ146A2.002'}, {'qa': 1}, {'source_age_days': 8},
                    {'source_age_days': -1}, {'valid_at': '2027-01-11T00:00:00Z'}):
        assert select([dict(r, **changes) for r in early], cutoff, pixel) == {}
    assert select(early[:1], cutoff, pixel) == {}
    print('PASS route integrity and paired historical context receipt, identity, age and revision checks')
