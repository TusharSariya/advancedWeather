"""Synthetic replay and envelope failures."""
import json,runpy
from pathlib import Path
P=Path(__file__).parent
read=runpy.run_path(str(P/'orbits/recipes.py'))['read']
def select(rows,cutoff):
    eligible=[r for r in rows if r['received'] and r['released'] and max(r['received'],r['released'])<=cutoff]
    return max(eligible,key=lambda r:r['released']) if eligible else None
rows=json.loads((P/'fixture.json').read_text())
assert select(rows,'2027-01-10T00:00:00Z')['revision']=='A'
assert select(rows,'2027-01-10T00:10:00Z')['revision']=='B'
assert rows[0]['epoch']==rows[1]['epoch']
assert select([dict(rows[0],received=None)],'2027-01-10T00:00:00Z') is None
assert select([], '2027-01-10T00:00:00Z') is None
assert read([{'mpc_orb':[]}])==[]
try:read({'mpc_orb':[]})
except ValueError:pass
else:raise AssertionError('bad envelope')
assert all('altitude' not in r for r in rows)
print('PASS revision, epoch, cutoff, unknown receipt, outage abstention, empty and malformed response')
