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

# Availability extension uses the original selector and fixture.
import csv
from copy import deepcopy
KEY=('source','route','product_version','access')
HEADER=list(KEY)+['disposition','purpose','reconsideration','checked_utc','evidence']
def validate(original, proposed):
    def keys(rows):
        result=[tuple(r[k] for k in KEY) for r in rows]
        if len(result)!=len(set(result)):raise ValueError('duplicate route')
        return set(result)
    if keys(original)!=keys(proposed):raise ValueError('coverage')
    for r in proposed:
        if set(r)!=set(HEADER) or not all(isinstance(v,str) and v.strip() for v in r.values()):raise ValueError('blank or extra field')
        if r['disposition'] not in {'Keep','Historical only','Fallback','Deferred','Rejected'}:raise ValueError('disposition')
        if r['route']=='legacy-tle' and (r['disposition']!='Rejected' or r['purpose']!='identifiers above 99999'):raise ValueError('long ID incompatibility')
        if r['route']=='first-last' and r['disposition']!='Historical only':raise ValueError('boundary is not replay')
with (P/'routes.csv').open() as file: original=list(csv.DictReader(file))
with (P/'dispositions.csv').open() as file:
    reader=csv.DictReader(file)
    assert reader.fieldnames==HEADER
    proposed=list(reader)
validate(original,proposed)
validate(original,list(reversed(proposed)))
invalid=[proposed[:-1],proposed+[proposed[0]]]
for route,field,value in [('legacy-tle','disposition','Keep'),('first-last','disposition','Keep'),('single-json-csv','disposition','Ready'),('local-cache','evidence',' ')]:
    changed=deepcopy(proposed)
    next(r for r in changed if r['route']==route)[field]=value
    invalid.append(changed)
for rows in invalid:
    try:validate(original,rows)
    except ValueError:pass
    else:raise AssertionError('invalid recommendation accepted')
def replay(versions, cutoff):
    eligible=[(receipt,select(row,receipt,cutoff)) for row,receipt in versions if select(row,receipt,cutoff) is not None]
    return max(eligible,key=lambda item:item[0])[1] if eligible else None
old=(a,f['received'])
revision=(dict(a,MEAN_MOTION=15.2),'2027-01-10T00:10:00Z')
for site in ('St Johns','Whitbourne'):
    assert replay([old],'2027-01-10T00:00:00Z')==a
    assert replay([revision,old],'2027-01-10T00:00:00Z')==a
    assert replay([old,revision],'2027-01-10T00:10:00Z')==revision[0]
    for receipt in (None,revision[1]):
        assert replay([(a,receipt)],'2027-01-10T00:00:00Z') is None
print('PASS route integrity and synthetic two-site revision replay')
