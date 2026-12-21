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
samples=json.loads((P/'orbits/examples.json').read_text())
record=read(samples[1]['value'])[0]
def coefficients(r):
    values=r['CAR']['coefficient_values']
    if len(values)!=len(r['CAR']['coefficient_names']) or any(type(v) not in (int,float) for v in values):raise ValueError('coefficient shape')
    return values
assert len(coefficients(record))==6
from copy import deepcopy
bad=deepcopy(record);bad['CAR']['coefficient_values'][0]='invalid'
try:coefficients(bad)
except ValueError:pass
else:raise AssertionError('malformed internal coefficient')
print('PASS typed synthetic CAR and malformed coefficient')
runpy.run_path(str(P/'availability_check.py'))['check'](select, rows)
