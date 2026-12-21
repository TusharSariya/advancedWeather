import json
from pathlib import Path
from datetime import datetime
if not __debug__:
    raise RuntimeError("Assertions required")
f=json.loads(Path(__file__).with_name('fixture.json').read_text())
def stamp(s):
    return datetime.fromisoformat(s.replace('Z','+00:00'))
def select(rows,cutoff):
    eligible=[r for r in rows if r['kind']=='observation' and r['station']=='STJ' and r['component']=='X' and r['unit']=='nT' and r['value'] not in (None,9999,99999) and r['received'] and stamp(r['received'])<=stamp(cutoff)]
    return max(eligible,key=lambda r:r['revision'],default=None)
def fallback(status,cache,cutoff):
    assert status in (429,503)
    return select(cache,cutoff)
a,b=f['records']
cut=f['cutoff']
assert select([a,b],cut)==a and a['value']==20 and a['quality']=='provisional'
assert select([a,b],b['received'])==b
assert select([b,a],cut)==a
forecast=dict(a,kind='forecast',revision=9)
assert select([forecast,a],cut)==a
for change in ({'received':None},{'value':99999},{'value':9999},{'station':'OTT'},{'unit':'counts'}):
    assert select([dict(a,**change)],cut) is None
for status in (429,503):
    assert fallback(status,[a,b],cut)==a
    assert fallback(status,[b],cut) is None
assert 'sighting' not in a
print('PASS station, units, roles, revision, missing values, cutoff and fallback')
import runpy,copy,xml.etree.ElementTree as ET
root=Path(__file__).parent
decode=runpy.run_path(str(root/'hourly/reader.py'))['decode']
native=json.loads((root/'hourly/sample.json').read_text())
parsed=decode(native)
assert parsed['range']==[20,10,None]
assert parsed['interval'][1]=='2027-01-10T00:00:00+00:00'
for key,value in [('hour',0),('hour',25),('range',[20,10])]:
    bad=copy.deepcopy(native);bad[key]=value
    try:decode(bad)
    except ValueError:pass
    else:raise AssertionError(key)
spec=json.loads((root/'fdsn/openapi.json').read_text())
for sample in json.loads((root/'fdsn/examples.json').read_text()):
    op=next(v['get'] for v in spec['paths'].values() if v['get']['operationId']==sample['operationId'])
    assert sample['method']=='get' and sample['direction']=='response'
    assert op['responses'][sample['status']]['content'][sample['mediaType']]['examples'][sample['id']]['value']==sample['value']
    if sample['mediaType']=='application/xml':assert ET.fromstring(sample['value']).tag.endswith('FDSNStationXML')
recipe=runpy.run_path(str(root/'fdsn/recipes.py'))['retrieve']
try:recipe()
except RuntimeError:pass
else:raise AssertionError("network guard")
print('PASS native hourly schema, midnight, nulls, XML, operation bindings and network guard')
runpy.run_path(str(root/'availability_check.py'))['check'](select, stamp, a, b, cut)
