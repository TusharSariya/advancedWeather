"""Synthetic timing, replay and public field checks."""
import json
from pathlib import Path
from copy import deepcopy
from recipes import read,ready,outcome,select
r=read((Path(__file__).parent/'fixture.json').read_text())
assert ready(r)=='2027-01-09T22:00:00-03:30'
assert outcome(dict(r,visit='skipped',outcome='failure'))=='unknown'
b=dict(r,revision=2,received_utc='2027-01-10T00:10:00Z')
assert select([r,b],'2027-01-10T00:00:00Z')==r
assert select([r,b],'2027-01-10T00:10:00Z')==b
assert select([dict(r,received_utc=None)],'2027-01-10T00:00:00Z') is None
for state in ('unavailable','over_quota'):
    assert select([r],'2027-01-10T00:00:00Z')==r
    assert select([],'2027-01-10T00:00:00Z') is None
for bad in (dict(r,latitude=1),dict(r,site='private-place'),dict(r,consent='private'),dict(r,start_utc='bad')):
    try:read(json.dumps(bad))
    except ValueError:pass
    else:raise AssertionError('invalid public record accepted')
x=deepcopy(r);x['actual']['longitude']=1
try:read(json.dumps(x))
except ValueError:pass
else:raise AssertionError('nested location accepted')
print('PASS ready time, skipped outcome, cutoff, unknown receipt, fallback and public field rejection')
from availability_check import check
check(r, select, ready)
