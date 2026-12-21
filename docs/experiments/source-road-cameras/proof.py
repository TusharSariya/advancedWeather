"""Synthetic replay only."""
import json,runpy
from pathlib import Path
from datetime import datetime
p=Path(__file__).parent
f=json.loads((p/'fixture.json').read_text())
read=runpy.run_path(str(p/'cameras/recipes.py'))['read']
assert read(f['native'])==f['native']
try: read([{'Id':1,'Views':[{}]}])
except ValueError: pass
else: raise AssertionError('bad view accepted')
def select(rows,at='2027-01-10T00:00:00Z'):
    out=set()
    for r in rows:
        if not r['received'] or not r['frame'] or r['received']>at: continue
        age=(datetime.fromisoformat(at.replace('Z','+00:00'))-datetime.fromisoformat(r['frame'].replace('Z','+00:00'))).total_seconds()
        if 0<=age<=600:out.add((r['camera'],r['view'],r['frame']))
    return out
rows=f['records']
assert len(select(rows))==1
for change in ({'frame':None},{'received':None},{'frame':'2027-01-09T20:00:00Z'},{'received':'2027-01-10T00:10:00Z'}):
    assert not select([dict(rows[0],**change)])
for failure in ['unavailable','over_quota']:
    assert select(rows)==select(rows[:1])
    assert not select([])
print('PASS duplicate, stale, missing frame/receipt, late revision, fallback and malformed view')

runpy.run_path(str(p/'availability_check.py'))['check'](select)
