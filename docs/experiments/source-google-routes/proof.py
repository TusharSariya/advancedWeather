import json,sys
from pathlib import Path
p=Path(__file__).parent
sys.path.insert(0,str(p/'routes'))
from recipes import matrix
f=json.loads((p/'fixture.json').read_text())
def select(received,available=True):
    return matrix(f['elements']) if available and received and received<='2027-01-10T00:00:00Z' else None
r=select(f['received'])
assert len(r)==4 and r[(0,1)]==(120,100) and r[(1,1)] is None
assert select(None) is None and select('2027-01-10T00:10:00Z') is None
assert select(f['received'],False) is None
for bad in [f['elements'][:-1],f['elements']+[f['elements'][0]],[dict(x,duration=None) for x in f['elements']]]:
    try:matrix(bad)
    except ValueError:pass
    else:raise AssertionError('malformed matrix accepted')
print('PASS dimensions, traffic separation, failed element, late/unknown receipt, outage, duplicate and malformed duration')

# Synthetic availability extension. No provider clock or expiry is inferred.
import csv
from copy import deepcopy
from datetime import datetime
KEY = ('source', 'route', 'product_version', 'access')
HEADER = list(KEY) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']
with (p/'routes.csv').open(newline='') as stream:
    original = list(csv.DictReader(stream))
with (p/'dispositions.csv').open(newline='') as stream:
    reader = csv.DictReader(stream)
    assert reader.fieldnames == HEADER
    proposed = list(reader)

def validate(rows):
    keys = [tuple(row[k] for k in KEY) for row in rows]
    if len(keys) != len(set(keys)) or set(keys) != {tuple(r[k] for k in KEY) for r in original}:
        raise ValueError('route coverage')
    for row in rows:
        if set(row) != set(HEADER) or not all(isinstance(v,str) and v.strip() for v in row.values()):
            raise ValueError('blank or extra field')
        if row['disposition'] not in {'Keep','Fallback','Deferred','Historical only','Rejected'}:
            raise ValueError('disposition')
        if row['route'] in {'demo-route','retained-result'} and row['disposition'] != 'Deferred':
            raise ValueError('unverified entitlement or replay promoted')
        if row['checked_utc'] != '2026-12-21':
            raise ValueError('review date')
validate(proposed)
validate(list(reversed(proposed)))
bad_tables = [proposed[:-1], proposed+[proposed[0]]]
for route, field, value in [('matrix','evidence',' '), ('route','disposition','Ready'),
                            ('retained-result','disposition','Keep'), ('demo-route','disposition','Fallback')]:
    changed = deepcopy(proposed)
    next(row for row in changed if row['route']==route)[field] = value
    bad_tables.append(changed)
for rows in bad_tables:
    try: validate(rows)
    except ValueError: pass
    else: raise AssertionError('bad recommendations accepted')

sites = ('St Johns', 'Whitbourne')
target = '2027-01-10T02:00:00Z'
cutoff = '2027-01-10T00:00:00Z'
base = dict(received=f['received'], departure=target, sites=sites,
            preference='TRAFFIC_AWARE', fallback=False, complete=True,
            revision=1, elements=f['elements'])
def replay(versions, decision):
    eligible = [v for v in versions if v['received'] is not None
                and datetime.fromisoformat(v['received']) <= datetime.fromisoformat(decision)
                and v['departure']==target and v['sites']==sites
                and v['preference']=='TRAFFIC_AWARE' and not v['fallback'] and v['complete']]
    if not eligible: return None
    chosen = max(eligible, key=lambda v: (datetime.fromisoformat(v['received']),v['revision']))
    return matrix(chosen['elements'])
late = deepcopy(base)
late.update(received='2027-01-10T00:10:00Z', revision=2)
late['elements'][1]['duration']='240s'
assert replay([base,late],cutoff)==r
assert replay([late,base],late['received'])[(0,1)]==(240,100)
for field,value in [('received',None),('received',late['received']),('departure','2027-01-09T02:00:00Z'),
                    ('sites',tuple(reversed(sites))),('preference','TRAFFIC_UNAWARE'),
                    ('fallback',True),('complete',False)]:
    assert replay([dict(base, **{field:value})],cutoff) is None
assert replay([base],cutoff)[(1,1)] is None
print('PASS recommendation integrity, identity, departure, incomplete stream, fallback and immutable earlier replay')
