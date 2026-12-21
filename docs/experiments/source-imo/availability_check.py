"""Synthetic receipt and recommendation checks. No provider access."""
import csv
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = list(KEY) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']
PURPOSE = {'web': 'human event discovery', 'pdf': 'edition-pinned event context',
           'structured': 'machine calendar extraction', 'local': 'offline contract verification'}


def validate(original, rows):
    def keys(values):
        result = [tuple(r[k] for k in KEY) for r in values]
        if len(result) != len(set(result)):
            raise ValueError('duplicate')
        return set(result)
    if keys(original) != keys(rows):
        raise ValueError('coverage')
    for r in rows:
        if set(r) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in r.values()):
            raise ValueError('shape or blank')
        if r['disposition'] not in {'Keep', 'Fallback', 'Historical only', 'Deferred', 'Rejected'}:
            raise ValueError('disposition')
        if r['purpose'] != PURPOSE[r['route']]:
            raise ValueError('unsupported purpose')
        if r['route'] == 'structured' and r['disposition'] != 'Deferred':
            raise ValueError('unverified export')
        if r['checked_utc'] != '2026-12-21':
            raise ValueError('audit date')


def select(records, read, cutoff, target, shower, edition):
    eligible = [r for r in records if read(r, cutoff) is not None
                and r['shower'] == shower and r['edition'] == edition
                and r['start'] <= target < r['end']]
    return max(eligible, key=lambda r: r['received']) if eligible else None


def check(read, fixture):
    original = list(csv.DictReader((ROOT / 'routes.csv').open()))
    rows = list(csv.DictReader((ROOT / 'dispositions.csv').open()))
    validate(original, rows)
    validate(original, rows[::-1])
    invalid = [rows[:-1], rows + [rows[0]]]
    for route, field, value in [('pdf', 'disposition', 'Ready'), ('pdf', 'evidence', ''),
                                ('local', 'purpose', 'live forecast'),
                                ('structured', 'disposition', 'Keep'),
                                ('web', 'checked_utc', 'yesterday')]:
        bad = deepcopy(rows)
        next(r for r in bad if r['route'] == route)[field] = value
        invalid.append(bad)
    for bad in invalid:
        try:
            validate(original, bad)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid recommendation accepted')
    cutoff = '2027-01-10T00:00:00Z'
    target = '2027-01-10T02:00:00Z'
    def choose(records, decision=cutoff):
        return select(records, read, decision, target, 'Quadrantids', fixture['edition'])
    assert choose([fixture]) is None  # Available but expired at the target.
    early = dict(fixture, end='2027-01-10T03:00:00Z')
    late = dict(early, received='2027-01-10T00:10:00Z', zhr=70)
    for site in ('St Johns', 'Whitbourne'):
        assert site and choose([early]) == early
        assert choose([early, late]) == early
        assert choose([late, early]) == early
        assert choose([early, late], '2027-01-10T00:10:00Z') == late
        for changes in ({'received': None}, {'received': late['received']},
                        {'shower': 'Geminids'}, {'edition': 'synthetic-old'},
                        {'time_scale': None}, {'end': fixture['end']}):
            assert choose([dict(early, **changes)]) is None
    print('PASS availability route integrity, identity, target validity and immutable midnight replay')
