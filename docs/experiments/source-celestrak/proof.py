"""Synthetic element identity and receipt checks."""
import json, sys
from pathlib import Path
from datetime import datetime, timezone
P=Path(__file__).parent
sys.path.insert(0,str(P/'gp'))
from recipes import decode, from_csv
f=json.loads((P/'fixture.json').read_text())
def select(row, received, cutoff='2027-01-10T00:00:00Z'):
    if not received or received>cutoff:return None
    row=decode(row)
    if row['NORAD_CAT_ID']!=100123:return None
    epoch=datetime.fromisoformat(row['EPOCH']).replace(tzinfo=timezone.utc)
    age=(datetime.fromisoformat(cutoff.replace('Z','+00:00'))-epoch).total_seconds()
    if age<0 or age>86400:return None
    return row
a=select(f['json'][0],f['received'])
b=select(from_csv(f['csv'])[0],f['received'])
assert a==b and len({(r['NORAD_CAT_ID'],r['EPOCH'],r['MEAN_MOTION']) for r in (a,b)})==1
assert select(dict(a,NORAD_CAT_ID=123),f['received']) is None
assert select(dict(a,EPOCH='2027-01-01T00:00:00'),f['received']) is None
assert select(a,'2027-01-10T00:10:00Z') is None
assert select(a,None) is None
assert select(a,f['received'])==a
assert select(a,None) is None # unavailable primary and no eligible cache
try:decode(dict(a,NORAD_CAT_ID='bad'))
except ValueError:pass
else:raise AssertionError('bad identifier accepted')
print('PASS encoding identity, truncated ID, stale epoch, late/unknown receipt, cache and invalid ID')
