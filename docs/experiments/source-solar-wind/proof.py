import json
from pathlib import Path
from datetime import datetime
if not __debug__:
    raise RuntimeError("Run without -O")
f=json.loads(Path(__file__).with_name("fixture.json").read_text())
def time(s):
    return datetime.fromisoformat(s.replace("Z","+00:00"))
def pair(m,w,cutoff):
    for r in (m,w):
        if r["received"] is None or time(r["received"])>time(cutoff):
            return None
        if not 0 <= (time(cutoff)-time(r["valid"])).total_seconds() <= 300:
            return None
    if m["valid"]!=w["valid"] or m["source"]!=w["source"] or m["frame"]!="GSM" or m["unit"]!="nT" or w["unit"]!="km/s":
        return None
    if m["value"] is None or w["value"] is None:
        return None
    return m["value"],w["value"]
def fallback(status,m,w,cutoff):
    if status not in ("unavailable","over_quota"):
        raise ValueError(status)
    return pair(m,w,cutoff)
m,w,c=f["mag"],f["wind"],f["cutoff"]
assert pair(m,w,c)==(-5,400)
assert pair(dict(m,frame="GSE"),w,c) is None
assert pair(m,dict(w,valid="2027-01-09T23:40:00Z"),c) is None
assert pair(dict(m,received=None),w,c) is None
later="2027-01-10T00:10:00Z"
newm=dict(m,received=later,valid=later,value=-8)
neww=dict(w,received=later,valid=later)
assert pair(newm,neww,c) is None
assert pair(newm,neww,later)==(-8,400)
assert pair(m,w,c)==(-5,400)
for s in ("unavailable","over_quota"):
    assert fallback(s,m,w,c)==(-5,400)
    assert fallback(s,m,dict(w,value=None),c) is None
print("PASS sign, units, time, frame, gaps, late receipt and fallback")
import runpy
native=runpy.run_path(str(Path(__file__).parent/'swpc/recipes.py'))
examples=json.loads((Path(__file__).parent/'swpc/examples.json').read_text())
for sample in examples:
    if sample['status']=='200':
        field='bz_gsm' if sample['operationId']=='read_mag' else 'proton_speed'
        assert native['read'](json.dumps(sample['value']),field)==sample['value']
for raw in ('{}','[]','[{"source":"synthetic"}]'):
    try:
        native['read'](raw,'bz_gsm')
    except ValueError:
        pass
    else:
        raise AssertionError('bad native record accepted')
print('PASS native response and missing-field failures')
