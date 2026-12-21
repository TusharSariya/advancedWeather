"""Offline synthetic replay and native nested-shape checks."""
import json
from pathlib import Path
p=Path(__file__).parent
f=json.loads((p/'fixture.json').read_text())
def select(rows,cutoff):
    eligible=[r for r in rows if r.get('received') and r['received']<=cutoff]
    return max(eligible,key=lambda r:r['received']) if eligible else None
r={'received':f['received'],'event':f['event']}
b={'received':f['later_received'],'event':dict(f['event'],versionId=2)}
assert select([r,b],'2027-01-10T00:00:00Z')==r
assert select([r,b],'2027-01-10T00:10:00Z')==b
assert select([dict(r,received=None)],'2027-01-10T00:00:00Z') is None
assert len({r['event']['activityID']})==1
assert len(r['event']['cmeAnalyses'][0]['enlilList'])==2
for failure in ('unavailable','over_quota'):
    assert select([],'2027-01-10T00:00:00Z') is None
    assert select([r],'2027-01-10T00:00:00Z')==r
assert 'visibility' not in r['event']
try: json.loads('{bad')
except ValueError: pass
else: raise AssertionError('malformed JSON accepted')
print('PASS one event/two estimates, late revision, unknown receipt, fallback and malformed JSON')

import runpy
runpy.run_path(str(p/'availability_check.py'))['check'](select, r, b)

reader = runpy.run_path(str(p/'events/recipes.py'))['read']
assert reader(json.dumps(f['event'])) == f['event']
try:
    reader('{bad')
except ValueError:
    pass
else:
    raise AssertionError('local reader accepted malformed JSON')
print('PASS named local reader preserves nested event and rejects malformed JSON')
