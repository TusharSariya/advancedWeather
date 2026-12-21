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
