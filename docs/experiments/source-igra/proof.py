"""Synthetic normalised policy checks, no network or SDK."""
import json
from pathlib import Path
from datetime import datetime
if not __debug__:
    raise RuntimeError("Run without -O")
F = json.loads(Path(__file__).with_name('fixture.json').read_text())
def stamp(t):
    return datetime.fromisoformat(t.replace('Z', '+00:00'))
def select(rows, cutoff):
    eligible = [r for r in rows if r['received'] is not None
                and stamp(r['received']) <= stamp(cutoff)
                and stamp(r['launch']) <= stamp(cutoff)]
    return max(eligible, key=lambda r:r['revision']) if eligible else None
def humidity(r):
    return None if r['humidity'] == -9999 or r['quality'] != 'valid' else r['humidity']
def fallback(status, cache, cutoff):
    if status not in ('unavailable', 'over_quota'):
        raise ValueError(status)
    return select(cache, cutoff)
a, cutoff = F['record'], F['cutoff']
assert (a['pressure_hpa'],a['height_reference'],a['launch']) == (900,'geopotential','2027-01-09T23:00:00Z')
assert humidity(a) is None
assert humidity(dict(a,humidity=0,quality='valid')) == 0
b = dict(a,id='B',revision=2,received='2027-01-10T00:10:00Z')
assert select([a,b],cutoff)==a
assert select([a,b],b['received'])==b
assert select([dict(a,launch='2027-01-10T01:00:00Z')],cutoff) is None
assert select([dict(a,received=None)],cutoff) is None
for status in ('unavailable','over_quota'):
    assert fallback(status,[a,b],cutoff)==a
    assert fallback(status,[b],cutoff) is None
print('PASS pressure, height, launch, missing humidity, cutoff, unknown and fallback')
import runpy
import io
import zipfile
native = runpy.run_path(str(Path(__file__).parent/'download/recipes.py'))
buf = io.BytesIO()
with zipfile.ZipFile(buf,'w') as z:
    z.writestr('CAM00071801-data.txt','# synthetic header\nsynthetic 900 hPa level\n')
assert '900' in native['read_archive'](buf.getvalue())
try:
    native['read_archive'](b'bad zip')
except zipfile.BadZipFile:
    pass
else:
    raise AssertionError('invalid ZIP accepted')
try:
    native['retrieve'](None,'CAM00071801')
except RuntimeError:
    pass
else:
    raise AssertionError('network default enabled')
print('PASS native ZIP envelope and opt-in recipe')
availability = runpy.run_path(str(Path(__file__).with_name('availability_check.py')))
availability['check'](select, stamp, a, cutoff)
