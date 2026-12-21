"""Offline planning policy, not an operational instrument adapter."""
import csv
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from recipes import eligible, instant

ROOT = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = 'source,route,product_version,access,disposition,purpose,reconsideration,checked_utc,evidence'.split(',')
PURPOSE = {'manual': 'visual baseline', 'camera-fits': 'camera detection',
           'weather-archive': 'weather context', 'photometer': 'sky brightness',
           'telescope-fits': 'telescope image quality'}


def validate(original, rows):
    def keys(items):
        result = [tuple(r[k] for k in KEY) for r in items]
        if len(result) != len(set(result)):
            raise ValueError('duplicate route')
        return set(result)
    if keys(original) != keys(rows):
        raise ValueError('missing or invented route')
    for row in rows:
        if set(row) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in row.values()):
            raise ValueError('invalid fields')
        if row['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('invalid disposition')
        if row['purpose'] != PURPOSE[row['route']]:
            raise ValueError('measurement purpose changed')
        if row['checked_utc'] != '2026-12-21':
            raise ValueError('review date missing')


def select(rows, cutoff, identity):
    candidates = [r for r in rows if (r['site'], r['device'], r['measurement']) == identity
                  and eligible(r, cutoff)
                  and timedelta(0) <= instant(cutoff) - instant(r['end']) <= timedelta(minutes=5)]
    return max(candidates, key=lambda r: r['revision']) if candidates else None


def check(fixture):
    original = list(csv.DictReader((ROOT / 'routes.csv').open()))
    with (ROOT / 'dispositions.csv').open() as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == HEADER
        rows = list(reader)
    validate(original, rows)
    validate(original, list(reversed(rows)))
    invalid = [rows[:-1], rows + [rows[0]]]
    for field, value in [('disposition', 'Ready'), ('purpose', 'forecast'),
                         ('evidence', ''), ('checked_utc', ''), ('extra', 'bad')]:
        altered = deepcopy(rows)
        next(r for r in altered if r['route'] == 'camera-fits')[field] = value
        invalid.append(altered)
    for bad in invalid:
        try:
            validate(original, bad)
        except ValueError:
            pass
        else:
            raise AssertionError('bad table accepted')
    cutoff = '2027-01-10T00:00:00Z'
    for site, record in zip(('St Johns', 'Whitbourne'), fixture):
        early = dict(record, site=site)
        identity = (site, early['device'], early['measurement'])
        late = dict(early, revision=2, received='2027-01-10T00:10:00Z')
        assert select([early], cutoff, identity) == early
        assert select([late, early], cutoff, identity) == early
        assert select([late], cutoff, identity) is None
        assert select([early], '2027-01-10T02:00:00Z', identity) is None
        for patch in ({'received': None}, {'site': 'wrong'}, {'device': 'wrong'},
                      {'measurement': 'visual'}, {'health': 'failed'}, {'calibration': None},
                      {'start': '2027-01-09T22:59:00Z', 'end': '2027-01-09T22:59:30Z'}):
            assert select([dict(early, **patch)], cutoff, identity) is None
        revision = dict(early, revision=2, received='2027-01-10T00:01:00Z')
        assert select([early, revision], cutoff, identity) == early
        assert select([early, revision], '2027-01-10T00:01:00Z', identity) == revision
    print('PASS five route dispositions and synthetic two-site observation replay')
