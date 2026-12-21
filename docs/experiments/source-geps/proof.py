import json
from pathlib import Path
from datetime import datetime
if not __debug__:
    raise RuntimeError("Run without -O")
f=json.loads(Path(__file__).with_name("fixture.json").read_text())
def stamp(s):
    return datetime.fromisoformat(s.replace("Z","+00:00"))
def choose(rows,cutoff):
    valid=[r for r in rows if r["kind"]=="member" and r["member"]=="7"
           and r["grid"]=="synthetic-grid-v1" and r["units"]=="m/s"
           and r["received"] is not None and stamp(r["received"])<=stamp(cutoff)]
    return max(valid,key=lambda r:r["revision"]) if valid else None
def fallback(status,cache,cutoff):
    if status not in ("unavailable","over_quota"):
        raise ValueError(status)
    return choose(cache,cutoff)
a=f["record"];cut=f["cutoff"]
b=dict(a,revision=2,value=9,received="2027-01-10T00:10:00Z")
assert choose([a,b],cut)==a
assert (a["value"],a["member"],a["run"],a["grid"])==(5,"7","2027-01-09T18:00:00Z","synthetic-grid-v1")
assert choose([a,b],b["received"])==b
for key,val in [("kind","probability"),("kind","retirement_notice"),("received",None),("grid","different"),("member",None)]:
    assert choose([dict(a,**{key:val})],cut) is None
for status in ("unavailable","over_quota"):
    assert fallback(status,[a,b],cut)==a
    assert fallback(status,[b],cut) is None
assert a["published"] is None
print("PASS member, provenance, probability, notice, grid, cutoff, missing and fallback")
import runpy
root=Path(__file__).parent
w=runpy.run_path(str(root/"geomet/recipes.py"))
samples=json.loads((root/"geomet/examples.json").read_text())
assert w["layers"](samples[0]["value"])==["GEPS.DIAG.24_PRMM.ERGE1"]
try:
    w["layers"](samples[1]["value"])
except ValueError: pass
else: raise AssertionError("exception accepted")
reader=runpy.run_path(str(root/"files/recipes.py"))
assert reader["read_decoded"](root/"files/success.json")["values"]==[5.0]
try:
    reader["read_decoded"](root/"files/missing-member.json")
except ValueError: pass
else: raise AssertionError("missing member accepted")
for func in (w["discover"],lambda: reader["decode_grib"]("unused.grib2")):
    try:func()
    except RuntimeError:pass
    else:raise AssertionError("opt-in absent")
print("PASS XML shape, native key subset, errors and opt-in")

# Availability extension. All values and receipts below are synthetic.
import csv
from copy import deepcopy
keys = ('source', 'route', 'product_version', 'access')
header = 'source route product_version access disposition purpose reconsideration checked_utc evidence'.split()
with (root/'routes.csv').open(newline='') as stream:
    routes = list(csv.DictReader(stream))
with (root/'dispositions.csv').open(newline='') as stream:
    table = csv.DictReader(stream)
    assert table.fieldnames == header
    decisions = list(table)
expected = {'Datamart GRIB2': ('Fallback', 'member retrieval'),
            'AMQP via Sarracenia': ('Keep', 'member retrieval'),
            'GeoMet WMS': ('Rejected', 'member trajectory'),
            'Catalogue': ('Keep', 'discovery'),
            'Local fixture': ('Keep', 'offline regression')}
def validate(rows):
    def identities(items):
        ids = [tuple(r[k] for k in keys) for r in items]
        if len(ids) != len(set(ids)):
            raise ValueError('duplicate')
        return set(ids)
    if identities(rows) != identities(routes):
        raise ValueError('coverage')
    for row in rows:
        if set(row) != set(header) or not all(isinstance(v,str) and v.strip() for v in row.values()):
            raise ValueError('blank or malformed')
        if row['disposition'] not in {'Keep','Historical only','Fallback','Deferred','Rejected'}:
            raise ValueError('disposition')
        if (row['disposition'], row['purpose']) != expected[row['route']]:
            raise ValueError('purpose or recommendation changed')
        datetime.fromisoformat(row['checked_utc'])
validate(decisions)
validate(list(reversed(decisions)))
bad = [decisions[:-1], decisions+[decisions[0]]]
for field,value in [('disposition','Ready'),('purpose','observation'),('evidence',' '),('access','live'),('checked_utc','bad')]:
    changed=deepcopy(decisions)
    changed[0][field]=value
    bad.append(changed)
for rows in bad:
    try: validate(rows)
    except ValueError: pass
    else: raise AssertionError('bad recommendations accepted')

run='2027-01-09T12:00:00Z'
slots={(site,valid) for site in ('St Johns','Whitbourne')
       for valid in ('2027-01-10T00:00:00Z','2027-01-10T03:00:00Z')}
early=[dict(a,run=run,site=site,valid=valid) for site,valid in sorted(slots)]
def window(rows, cutoff):
    selected=[]
    for site, valid in sorted(slots):
        row=choose([r for r in rows if r['run']==run and r['site']==site and r['valid']==valid],cutoff)
        if row is None: return []
        selected.append(row)
    return selected
def ordered(rows):
    return sorted(rows,key=lambda r:(r['site'],r['valid']))
late=[dict(r,revision=2,value=9,received='2027-01-10T00:10:00Z') for r in early]
assert window(early,cut)==ordered(early)
assert window(early+late,cut)==ordered(early)
assert window(list(reversed(early+late)),cut)==ordered(early)
assert window(early+late,'2027-01-10T00:10:00Z')==ordered(late)
assert window(early[:-1],cut)==[]
for field,value in [('received',None),('received','2027-01-10T00:10:00Z'),('run','2027-01-08T12:00:00Z'),('kind','probability'),('member','8'),('grid','wrong')]:
    assert window([dict(r,**{field:value}) for r in early],cut)==[]
print('PASS route integrity, two-site brackets, stale run and immutable earlier replay')
