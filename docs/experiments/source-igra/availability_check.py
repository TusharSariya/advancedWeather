"""Offline IGRA recommendation integrity and observation eligibility."""
import csv
from copy import deepcopy
from datetime import timedelta
from pathlib import Path

KEY = ('source', 'route', 'product_version', 'access')
HEADER = list(KEY) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']
PURPOSE = dict(zip(('inventory', 'recent station', 'full station', 'monthly and derived', 'local fixture'),
                   ('station discovery', 'live profile context', 'historical vertical profiles',
                    'aggregate and derived diagnostics', 'offline policy regression')))


def validate(original, rows):
    def keys(items):
        result = [tuple(r[k] for k in KEY) for r in items]
        if len(result) != len(set(result)):
            raise ValueError('duplicate route')
        return set(result)
    if keys(original) != keys(rows):
        raise ValueError('coverage mismatch')
    for r in rows:
        if set(r) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in r.values()):
            raise ValueError('blank or extra field')
        if r['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('invalid disposition')
        if r['purpose'] != PURPOSE[r['route']]:
            raise ValueError('wrong product purpose')


def check(select, stamp, record, cutoff):
    root = Path(__file__).parent
    with (root/'routes.csv').open() as f:
        original = list(csv.DictReader(f))
    with (root/'dispositions.csv').open() as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == HEADER
        rows = list(reader)
    validate(original, rows)
    validate(list(reversed(original)), list(reversed(rows)))
    invalid = [rows[:-1], rows + [rows[0]]]
    for field, value in [('purpose', 'forecast'), ('disposition', 'Ready'), ('evidence', ''), ('access', 'other')]:
        changed = deepcopy(rows)
        changed[0][field] = value
        invalid.append(changed)
    for bad in invalid:
        try:
            validate(original, bad)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid recommendations accepted')

    def eligible(records, when):
        matching = [r for r in records if r['station'] == 'SYNTHETIC01'
                    and r['kind'] == 'profile' and r['complete']
                    and stamp(when)-stamp(r['launch']) <= timedelta(hours=2)]
        return select(matching, when)

    a = dict(record, station='SYNTHETIC01', kind='profile', complete=True)
    late = dict(a, revision=2, received='2027-01-10T00:10:00Z')
    for site in ('St Johns', 'Whitbourne'):
        assert eligible([a], cutoff) == a, site
        assert eligible([a, late], cutoff) == a
        assert eligible([late, a], cutoff) == a
        assert eligible([a, late], late['received']) == late
    for changes in ({'received': None}, {'received': late['received']},
                    {'station': 'WRONG'}, {'kind': 'monthly'}, {'complete': False},
                    {'launch': '2027-01-09T20:00:00Z'},
                    {'launch': '2027-01-10T01:00:00Z'}):
        assert eligible([dict(a, **changes)], cutoff) is None
    print('PASS IGRA availability, route integrity, product identity, age and receipt replay')
