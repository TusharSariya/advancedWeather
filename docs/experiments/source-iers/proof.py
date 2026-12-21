import json
from pathlib import Path
from datetime import datetime

def time(v):
    return datetime.fromisoformat(v.replace('Z', '+00:00'))

def select(rows, cutoff, target):
    eligible = [r for r in rows if r['received'] is not None
                and time(r['received']) <= time(cutoff)
                and time(r['start']) <= time(target) < time(r['end'])
                and time(target) < time(r['leap_expiry'])
                and r['flag'] in ('predicted', 'final') and r['unit'] == 's']
    return max(eligible, key=lambda r: time(r['received']), default=None)

def main():
    if not __debug__:
        raise RuntimeError('Assertions required')
    f = json.loads(Path(__file__).with_name('fixture.json').read_text())
    a, b = f['rows']
    chosen = select([a,b],f['cutoff'],f['target'])
    assert chosen['value'] == 0.1 and chosen['unit'] == 's' and chosen['flag'] == 'predicted'
    assert chosen['start'] == '2027-01-10T00:00:00Z'
    assert select([a],f['cutoff'],f['target']) == chosen
    assert select([a,b],b['received'],f['target']) == b
    for bad in [dict(a,received=None),dict(a,end=f['target']),dict(a,flag='unknown'),dict(a,leap_expiry=f['target'])]:
        assert select([bad],f['cutoff'],f['target']) is None
    for status in ['unavailable','over_quota']:
        cache = [a,b]
        assert select(cache,f['cutoff'],f['target']) == a
        assert select([],f['cutoff'],f['target']) is None
    print('PASS sign, units, effective time, prediction, cutoff, equality, coverage, expiry and fallback')
if __name__ == '__main__':
    main()

import importlib.util
import tempfile
base = Path(__file__).parent / 'local'
spec = importlib.util.spec_from_file_location('iers_local', base / 'recipes.py')
reader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reader)
assert reader.read(base / 'example.json')['UT1_UTC'] == 0.1
with tempfile.TemporaryDirectory() as tmp:
    badpath = Path(tmp) / 'bad.json'
    row = json.loads((base / 'example.json').read_text())
    for changed in [dict(row, unit='ms'), dict(row, status='extrapolated'), dict(row, MJD='bad'), {}]:
        badpath.write_text(json.dumps(changed))
        try:
            reader.read(badpath)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid sidecar accepted')
print('PASS local sidecar and four negative cases')

# Availability extension keeps the existing selector and native sidecar checks.
import csv
from copy import deepcopy
root = Path(__file__).parent
keys = ('source', 'route', 'product_version', 'access')
header = (*keys, 'disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence')
expected = {'bundled': ('Fallback', 'pinned geometry'),
            'IERS-A': ('Keep', 'predicted orientation'),
            'IERS-B': ('Historical only', 'final orientation evaluation'),
            'leap-seconds': ('Keep', 'time-scale context')}

def validate(original, rows):
    def identities(items):
        values = [tuple(r[k] for k in keys) for r in items]
        if len(values) != len(set(values)):
            raise ValueError('duplicate identity')
        return set(values)
    if identities(original) != identities(rows):
        raise ValueError('coverage mismatch')
    for r in rows:
        if set(r) != set(header) or not all(isinstance(v, str) and v.strip() for v in r.values()):
            raise ValueError('invalid fields')
        if r['disposition'] not in {'Keep', 'Fallback', 'Historical only', 'Deferred', 'Rejected'}:
            raise ValueError('invalid disposition')
        if (r['disposition'], r['purpose']) != expected[r['route']]:
            raise ValueError('inconsistent orientation recommendation')
        datetime.fromisoformat(r['checked_utc'])

original = list(csv.DictReader((root / 'routes.csv').open()))
with (root / 'dispositions.csv').open() as handle:
    table = csv.DictReader(handle)
    assert tuple(table.fieldnames) == header
    rows = list(table)
validate(original, rows)
validate(original, list(reversed(rows)))
bad_tables = [rows[:-1], rows + [rows[0]]]
for field, value in [('disposition', 'Ready'), ('purpose', 'weather forecast'),
                     ('evidence', ' '), ('access', 'invented tier'),
                     ('checked_utc', 'unknown')]:
    bad = deepcopy(rows)
    bad[0][field] = value
    bad_tables.append(bad)
for bad in bad_tables:
    try:
        validate(original, bad)
    except ValueError:
        pass
    else:
        raise AssertionError('invalid recommendation accepted')
f = json.loads((root / 'fixture.json').read_text())
a, b = f['rows']
for site in ('St Johns', 'Whitbourne'):
    assert select([b, a], f['cutoff'], f['target']) == a
    for receipt in (None, b['received']):
        assert select([dict(a, received=receipt)], f['cutoff'], f['target']) is None
    for changes in ({'unit': 'ms'}, {'flag': 'extrapolated'}, {'start': b['end']}):
        assert select([dict(a, **changes)], f['cutoff'], f['target']) is None
    assert select([a, b], b['received'], f['target']) == b
    assert select([a, b], f['cutoff'], f['target']) == a
print('PASS availability route parity, negative tables and two-site receipt replay')
