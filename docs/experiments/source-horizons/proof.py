"""Synthetic geometry receipt policy; not a Horizons parser or #16 adapter."""
import copy
import csv
import json
from pathlib import Path

if not __debug__:
    raise RuntimeError('Run without -O')
ROOT = Path(__file__).resolve().parent
F = json.loads((ROOT / 'fixture.json').read_text())

def select(records, cutoff, site):
    usable = []
    for r in records:
        if (r['status'] != 200 or r.get('error') or not r['rows']
                or r['center'] != 'coord@399' or r['site'] != site
                or r['units'] != 'deg' or r['apparent'] != 'AIRLESS'
                or r['scale'] != 'UTC' or r['received'] is None
                or r['received'] > cutoff):
            continue
        if {row['valid'] for row in r['rows']} != set(F['required_times']):
            continue
        if any(row['az'] is None or row['el'] is None for row in r['rows']):
            continue
        usable.append(r)
    # Fixture versions explicitly ordered; not an inferred provider revision.
    return max(usable, key=lambda r: r['fixture_revision']) if usable else None

A, B = F['records']
cut = F['cutoff']
site = F['site']
assert select([A, B], cut, site)['id'] == 'A'
assert select([A, B], B['received'], site)['id'] == 'B'
assert select([B, A], cut, site)['id'] == 'A'
assert (A['rows'][0]['az'], A['rows'][0]['el'], A['units'], A['site']) == (79.3, 9.0, 'deg', site)
for key, value in [('rows', []), ('center', '500@399'), ('received', None), ('error', 'invalid request')]:
    bad = copy.deepcopy(A)
    bad[key] = value
    assert select([bad], cut, site) is None
for status in (429, 503):
    failed = copy.deepcopy(A)
    failed['status'] = status
    assert select([failed, A], cut, site) == A
    assert select([failed, B], cut, site) is None
rows = list(csv.DictReader((ROOT / 'routes.csv').open()))
assert len(rows) == 4 and all(len(r) == 11 and None not in r for r in rows)
assert all(r['live'] in {'supported','limited','unsupported','unknown'} for r in rows)
print('PASS 12 synthetic checks')

from native import read
for service in ('query-api', 'file-api'):
    examples = json.loads((ROOT / service / 'examples.json').read_text())
    for example in examples:
        if example['direction'] != 'response':
            continue
        if example['id'] == 'observer-success':
            parsed = read(example['value'])
            assert len(parsed) == 3 and parsed[0][1:] == (79.3, 9.0)
        else:
            try:
                read(example['value'])
            except ValueError:
                pass
            else:
                raise AssertionError('Unusable native output accepted')
try:
    read({'result': '$$SOE\n2027-Jan-10 00:00,nan,9.0,\n$$EOE'})
except ValueError:
    pass
else:
    raise AssertionError('Nonfinite angle accepted')
print('PASS native success/error/empty/malformed examples for both APIs')

from availability_check import check
check(select, F)
