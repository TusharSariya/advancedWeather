import json
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
if not __debug__:
    raise RuntimeError('Run without -O')
F=json.loads(Path(__file__).with_name('fixture.json').read_text())
def time(s):
    return datetime.fromisoformat(s.replace('Z','+00:00'))
def choose(rows, cutoff):
    eligible=[r for r in rows if r['received'] is not None
              and time(r['received'])<=time(cutoff)
              and timedelta(0)<=time(cutoff)-time(r['cycle'])<=timedelta(hours=6)
              and r['valid']==F['target']
              and all(r[k]['legend']=='synthetic-v1' for k in ('seeing','transparency'))]
    return max(eligible,key=lambda r:time(r['received'])) if eligible else None
a=F['record']
b=deepcopy(a)
b.update(id='B',received='2027-01-10T00:10:00Z',cycle='2027-01-10T00:00:00Z')
assert choose([a,b],F['cutoff'])==a
assert choose([a,b],b['received'])==b
assert a['seeing']!=a['transparency'] and a['seeing']['legend']=='synthetic-v1'
assert 'arcseconds' not in a['seeing']
assert a['published'] is None
stale=dict(a,cycle='2027-01-08T18:00:00Z',page_updated=F['cutoff'])
assert choose([stale],F['cutoff']) is None
assert choose([dict(a,received=None)],F['cutoff']) is None
bad=deepcopy(a)
bad['seeing']['legend']=None
assert choose([bad],F['cutoff']) is None
for status in ('unavailable','over_quota'):
    assert choose([a],F['cutoff'])==a
    assert choose([stale],F['cutoff']) is None
print('PASS categories, legend, cutoff, stale page, unknown and fallback')
import runpy
from tempfile import TemporaryDirectory
base=Path(__file__).parent/'download'
reader=runpy.run_path(str(base/'recipes.py'))['read_sidecar']
native=reader(base/'native.json')
assert native['decoded'][0]['values']==[4,None,3]
bad=deepcopy(native)
bad['decoded'][0]['values']=[6]
with TemporaryDirectory() as directory:
    p=Path(directory)/'bad.json'
    p.write_text(json.dumps(bad))
    try:
        reader(p)
    except ValueError:
        pass
    else:
        raise AssertionError('category 6 accepted')
print('PASS native sidecar and rejection')
