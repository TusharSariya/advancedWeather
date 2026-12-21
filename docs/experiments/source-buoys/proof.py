import json
from pathlib import Path
from datetime import datetime
if not __debug__:
    raise RuntimeError('Run without -O')
F=json.loads(Path(__file__).with_name('fixture.json').read_text())
def stamp(x):
    return datetime.fromisoformat(x.replace('Z','+00:00'))
def choose(rows,cutoff):
    eligible=[r for r in rows if r['received'] and stamp(r['received'])<=stamp(cutoff)
              and r['sea'] is not None and r['air'] is not None and r['units']=='degC'
              and r['quality']=='valid' and 0 <= (stamp(r['valid'])-stamp(r['position_time'])).total_seconds() <= 3600]
    return max(eligible,key=lambda r:r['revision']) if eligible else None
def fallback(status,cache,cutoff):
    if status not in ('unavailable','over_quota'):
        raise ValueError('unexpected')
    return choose(cache,cutoff)
a=F['record']
b=dict(a,id='B',revision=2,received='2027-01-10T00:10:00Z',sea=5)
assert (a['sea'],a['air'])==(4,6)
assert choose([a,b],F['cutoff'])==a
assert choose([a,b],b['received'])==b
for change in ({'sea':None},{'received':None},{'position_time':'2027-01-09T20:00:00Z'},{'quality':'suspect'}):
    assert choose([dict(a,**change)],F['cutoff']) is None
for status in ('unavailable','over_quota'):
    assert fallback(status,[a,b],F['cutoff'])==a
    assert fallback(status,[b],F['cutoff']) is None
print('PASS temperatures, position age, missingness, cutoff, equality and fallback')
import runpy
side=Path(__file__).parent/'local-records'
read=runpy.run_path(str(side/'recipes.py'))['read_record']
examples=json.loads((side/'examples.json').read_text())
assert read(examples['success'])['sea']==4
assert read(examples['missing_sea'])['sea'] is None
for bad in (examples['invalid_units'],dict(examples['success'],valid='2027-01-10T00:00:00')):
    try:
        read(bad)
    except ValueError:
        pass
    else:
        raise AssertionError('invalid sidecar accepted')
print('PASS local reader and invalid units/naive time')
download=runpy.run_path(str(Path(__file__).parent/'swob-download/recipes.py'))
url=download['request_url']('20270109','99999','2027-01-09-2300-99999-AUTO-swob.xml')
assert url.endswith('/20270109/99999/2027-01-09-2300-99999-AUTO-swob.xml')
assert download['parse_local']('<synthetic-example/>').tag=='synthetic-example'
try:
    download['request_url']('20270109','../','bad')
except ValueError:
    pass
else:
    raise AssertionError('invalid path')
try:
    download['parse_local']('<truncated')
except Exception:
    pass
else:
    raise AssertionError('truncated XML')
print('PASS marine path and opaque XML handling')

# Availability extension uses the original selector after station/age screening.
def context(rows, cutoff, station):
    rows = [r for r in rows if r['station'] == station and
            0 <= (stamp(cutoff)-stamp(r['valid'])).total_seconds() <= 7200]
    return choose(rows, cutoff)

assert context([a,b],F['cutoff'],a['station']) == a
assert context([a,b],b['received'],a['station']) == b
for change in ({'station':'another-buoy'}, {'valid':'2027-01-10T02:00:00Z'},
               {'valid':'2027-01-09T20:00:00Z'}, {'received':None},
               {'received':'2027-01-10T00:10:00Z'}):
    assert context([dict(a,**change)],F['cutoff'],a['station']) is None

import csv
from copy import deepcopy
root=Path(__file__).parent
with (root/'routes.csv').open(newline='') as f:
    routes=list(csv.DictReader(f))
with (root/'dispositions.csv').open(newline='') as f:
    reader=csv.DictReader(f)
    assert reader.fieldnames == 'source route product_version access disposition purpose reconsideration checked_utc evidence'.split()
    dispositions=list(reader)

def validate(original, proposed):
    key=lambda r: tuple(r[k] for k in ('source','route','product_version','access'))
    for rows in (original,proposed):
        if len({key(r) for r in rows}) != len(rows):
            raise ValueError('duplicate')
    if {key(r) for r in original} != {key(r) for r in proposed}:
        raise ValueError('coverage')
    purposes={'marine summary':'human context','GeoMet candidate':'machine coast contrast',
              'SWOB marine download':'machine coast contrast','local fixture':'offline contract testing'}
    for r in proposed:
        if None in r or not all(isinstance(v,str) and v.strip() for v in r.values()):
            raise ValueError('blank or extra field')
        if r['disposition'] not in {'Keep','Historical only','Fallback','Deferred','Rejected'}:
            raise ValueError('disposition')
        if r['purpose'] != purposes[r['route']]:
            raise ValueError('inappropriate purpose')
        if r['checked_utc'] != '2026-12-21':
            raise ValueError('review date')
validate(routes,dispositions)
validate(list(reversed(routes)),list(reversed(dispositions)))
invalid=[dispositions[:-1],dispositions+[dispositions[0]]]
for field,value in [('disposition','Live'),('purpose','forecast'),('evidence',' '),('checked_utc',''),(None,['extra'])]:
    rows=deepcopy(dispositions)
    rows[0][field]=value
    invalid.append(rows)
for rows in invalid:
    try:
        validate(routes,rows)
    except ValueError:
        pass
    else:
        raise AssertionError('invalid recommendation accepted')
try:
    validate(routes+[routes[0]],dispositions)
except ValueError:
    pass
else:
    raise AssertionError('duplicate original accepted')
print('PASS availability station identity, observation age, replay and recommendation integrity')
