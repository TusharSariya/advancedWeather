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
