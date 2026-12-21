import json
from pathlib import Path
from datetime import datetime
def stamp(s):
    return datetime.fromisoformat(s.replace('Z','+00:00'))
def choose(rows,cutoff,role):
    candidates=[r for r in rows if r['role']==role and r['received'] is not None and stamp(r['received'])<=stamp(cutoff)]
    return max(candidates,key=lambda r:r['revision'],default=None)
def fallback(status,cache,cutoff):
    if status not in (204,429,503):
        raise ValueError('unsupported status')
    return choose(cache,cutoff,'forecast')
if not __debug__:
    raise RuntimeError('Assertions required')
rows=json.loads(Path(__file__).with_name('fixture.json').read_text())
cutoff='2027-01-10T00:00:00Z'
assert choose(rows,cutoff,'forecast')['id']=='T1'
assert choose(rows,cutoff,'observation')['id']=='M1'
assert choose(rows,'2027-01-10T00:10:00Z','forecast')['id']=='T2'
assert choose(list(reversed(rows)),cutoff,'forecast')['id']=='T1'
assert rows[0]['visibility']==dict(value=6,unit='SM',comparison='>')
assert rows[0]['ceiling'] is None
assert choose([dict(rows[0],received=None)],cutoff,'forecast') is None
for status in (204,429,503):
    assert fallback(status,rows,cutoff)['id']=='T1'
    assert fallback(status,[rows[1]],cutoff) is None
print('PASS: roles, visibility bound, missing ceiling, late amendment, unknown receipt and three fallback cases')
p=Path(__file__).parent/'reports'
spec=json.loads((p/'openapi.json').read_text())
examples=json.loads((p/'examples.json').read_text())
assert set(spec['paths'])=={'/api/data/metar','/api/data/taf'}
for example in examples:
    operation=spec['paths']['/api/data/'+example['operationId']]['get']
    assert example['method']=='get' and example['direction']=='response'
    if example['status']=='200':
        assert isinstance(example['value'],list)
        assert example['value'][0]['icaoId']=='CYYT'
def station(rows):
    if not rows or not isinstance(rows,list) or any(not r.get('icaoId') for r in rows):
        raise ValueError('missing station')
    return rows
for bad in [[],[{}]]:
    try: station(bad)
    except ValueError: pass
    else: raise AssertionError('invalid data accepted')
print('PASS: native examples and missing station failures')
import gzip
import importlib.util
cache=Path(__file__).parent/'cache'
module_spec=importlib.util.spec_from_file_location('cache_reader',cache/'recipes.py')
reader=importlib.util.module_from_spec(module_spec)
module_spec.loader.exec_module(reader)
for kind in ('METAR','TAF'):
    raw=(cache/(kind.lower()+'.xml')).read_bytes()
    assert reader.read_xml(gzip.compress(raw),kind)[0].findtext('station_id')=='CYYT'
    for bad in (b'not gzip',gzip.compress(raw.replace(b'num_results="1"',b'num_results="2"')),gzip.compress(raw.replace(b'<station_id>CYYT</station_id>',b''))):
        try: reader.read_xml(bad,kind)
        except (ValueError,OSError): pass
        else: raise AssertionError('bad cache accepted')
print('PASS: metar-roundtrip, taf-roundtrip and six cache failure cases')
import runpy
runpy.run_path(str(Path(__file__).with_name('availability_check.py')))['check'](choose, rows)
