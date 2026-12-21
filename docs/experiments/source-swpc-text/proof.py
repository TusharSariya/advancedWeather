import json
from pathlib import Path
from datetime import datetime
if not __debug__:
    raise RuntimeError("Run without -O")
def instant(s):
    d = datetime.fromisoformat(s.replace('Z', '+00:00'))
    if d.utcoffset() is None:
        raise ValueError("offset required")
    return d
def select(rows, cutoff):
    valid = []
    for r in rows:
        try:
            if r['product'] != 'three-day' or r['received'] is None:
                continue
            if not instant(r['issued']) <= instant(r['received']) <= instant(cutoff):
                continue
            if (instant(r['end']) - instant(r['start'])).total_seconds() != 10800:
                continue
            valid.append(r)
        except (ValueError, TypeError, KeyError):
            continue
    return max(valid, key=lambda r:r['revision'], default=None)
def fallback(status, cache, cutoff):
    if status not in ('unavailable','over_quota'):
        raise ValueError(status)
    return select(cache, cutoff)
f = json.loads(Path(__file__).with_name('fixture.json').read_text())
a=f['record']
b=dict(a,id='B',revision=2,received='2027-01-10T00:10:00Z')
assert select([a,b],f['cutoff'])==a
assert select([a,b],b['received'])==b
assert select([b,a],f['cutoff'])==a
assert instant(a['start']).day==9 and instant(a['end']).day==10
assert select([dict(a,issued='changed header')],f['cutoff']) is None
assert select([dict(a,product='27-day')],f['cutoff']) is None
assert select([dict(a,received=None)],f['cutoff']) is None
for status in ('unavailable','over_quota'):
    assert fallback(status,[a,b],f['cutoff'])==a
    assert fallback(status,[b],f['cutoff']) is None
print('PASS interval, header, product role, cutoff, unknown receipt and fallback')

import runpy
import tempfile
base=Path(__file__).parent/'bulletins'
recipe=runpy.run_path(str(base/'recipes.py'))
samples=json.loads((base/'examples.json').read_text())
with tempfile.TemporaryDirectory() as temp:
    file=Path(temp)/'bulletin.txt'
    file.write_text(samples[0]['value'])
    assert recipe['read_local'](file)==samples[0]['value']
    file.write_text('invalid header')
    try:
        recipe['read_local'](file)
    except ValueError:
        pass
    else:
        raise AssertionError('bad header accepted')
try:
    recipe['fetch']('3-day-forecast')
except ValueError:
    pass
else:
    raise AssertionError('network allowed by default')
print('PASS local text reader, invalid header and default network guard')

runpy.run_path(str(Path(__file__).with_name('availability_check.py')))['check'](select, instant)
