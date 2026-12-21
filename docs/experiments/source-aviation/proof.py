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
