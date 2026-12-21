import json
from pathlib import Path
from datetime import datetime
if not __debug__:
    raise RuntimeError('Run without -O')
F=json.loads(Path(__file__).with_name('fixture.json').read_text())
def stamp(x):
    return datetime.fromisoformat(x.replace('Z','+00:00'))
def choose(rows,cutoff):
    eligible=[r for r in rows if r['received'] and stamp(r['received'])<=stamp(cutoff)
              and r['sea'] is not None and r['air'] is not None and r['units']=='degC'
              and r['quality']=='valid' and 0 <= (stamp(r['valid'])-stamp(r['position_time'])).total_seconds() <= 3600]
    return max(eligible,key=lambda r:r['revision']) if eligible else None
def fallback(status,cache,cutoff):
    if status not in ('unavailable','over_quota'):
        raise ValueError('unexpected')
    return choose(cache,cutoff)
a=F['record']
b=dict(a,id='B',revision=2,received='2027-01-10T00:10:00Z',sea=5)
assert (a['sea'],a['air'])==(4,6)
assert choose([a,b],F['cutoff'])==a
assert choose([a,b],b['received'])==b
for change in ({'sea':None},{'received':None},{'position_time':'2027-01-09T20:00:00Z'},{'quality':'suspect'}):
    assert choose([dict(a,**change)],F['cutoff']) is None
for status in ('unavailable','over_quota'):
    assert fallback(status,[a,b],F['cutoff'])==a
    assert fallback(status,[b],F['cutoff']) is None
print('PASS temperatures, position age, missingness, cutoff, equality and fallback')
import runpy
side=Path(__file__).parent/'local-records'
read=runpy.run_path(str(side/'recipes.py'))['read_record']
examples=json.loads((side/'examples.json').read_text())
assert read(examples['success'])['sea']==4
assert read(examples['missing_sea'])['sea'] is None
for bad in (examples['invalid_units'],dict(examples['success'],valid='2027-01-10T00:00:00')):
    try:
        read(bad)
    except ValueError:
        pass
    else:
        raise AssertionError('invalid sidecar accepted')
print('PASS local reader and invalid units/naive time')
download=runpy.run_path(str(Path(__file__).parent/'swob-download/recipes.py'))
url=download['request_url']('20270109','99999','2027-01-09-2300-99999-AUTO-swob.xml')
assert url.endswith('/20270109/99999/2027-01-09-2300-99999-AUTO-swob.xml')
assert download['parse_local']('<synthetic-example/>').tag=='synthetic-example'
try:
    download['request_url']('20270109','../','bad')
except ValueError:
    pass
else:
    raise AssertionError('invalid path')
try:
    download['parse_local']('<truncated')
except Exception:
    pass
else:
    raise AssertionError('truncated XML')
print('PASS marine path and opaque XML handling')
