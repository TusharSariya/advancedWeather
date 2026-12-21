"""Offline acceptance checks including rejected requests and artifact structure."""
import csv
import re
from calculator import ROOT, tiles, estimate, preflight, scenarios

assert len(tiles([(0,0),(44,44)])) == 1
assert len(tiles([(0,0),(44,45)])) == 2
assert estimate([(0,0),(44,44)],3)['chunks'] == 8
assert estimate([(0,0),(44,45)],3)['chunks'] == 16
assert estimate([(0,0)],24)['chunks'] == 64
assert estimate([(0,0)],360)['objects'] == 120
calls=[]
for bounds in ((101,1,1),(100,2,1),(100,1,2),(None,1,1),(100,1,None),(float('nan'),1,1),(-1,1,1)):
    try:
        preflight(*bounds,100,1,1,lambda:calls.append(1))
    except ValueError:
        pass
    else:
        raise AssertionError(bounds)
assert calls == []
preflight(100,1,1,100,1,1,lambda:calls.append(1))
assert calls == [1]
rows=list(scenarios())
assert len(rows)==24
for row in rows:
    if row['cache']=='warm':
        assert row['requests']==row['transfer_bytes']==0
    else:
        assert row['requests']==2+row['index_requests']+row['range_requests']
with (ROOT/'scenarios.csv').open() as f:
    assert list(csv.DictReader(f)) == [{k:str(v) for k,v in r.items()} for r in rows]
for path in ROOT.glob('*.csv'):
    with path.open() as f:
        rows=list(csv.reader(f)); assert all(len(r)==len(rows[0]) for r in rows)
for target in re.findall(r'\]\(([^)]+)\)',(ROOT/'README.md').read_text()):
    if not target.startswith('http'):
        assert (ROOT/target.split('#')[0]).exists(), target
print('PASS: hand counts, 24 scenarios, retry accounting, seven negative gates, exact limit, CSV and links')
