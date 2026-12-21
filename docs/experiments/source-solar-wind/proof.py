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

# Recommendations and observation-version replay remain entirely offline.
import csv
from copy import deepcopy
root = Path(__file__).parent
keys = ('source', 'route', 'product_version', 'access')
header = list(keys) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']
original = list(csv.DictReader((root / 'routes.csv').open()))
expected_purpose = {
    'current JSON': 'upstream observation context',
    'legacy windows': 'legacy observation ingestion',
    'product display': 'human historical observation context',
    'local fixture': 'synthetic contract verification',
}
def validate(rows):
    identities = [tuple(r[k] for k in keys) for r in rows]
    if len(set(identities)) != len(identities):
        raise ValueError('duplicate')
    if set(identities) != {tuple(r[k] for k in keys) for r in original}:
        raise ValueError('coverage')
    for r in rows:
        if set(r) != set(header) or not all(isinstance(v, str) and v.strip() for v in r.values()):
            raise ValueError('fields')
        if r['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('disposition')
        if r['purpose'] != expected_purpose[r['route']]:
            raise ValueError('observation purpose')
        datetime.strptime(r['checked_utc'], '%Y-%m-%d')
rows = list(csv.DictReader((root / 'dispositions.csv').open()))
validate(rows)
validate(list(reversed(rows)))
bad = [rows[:-1], rows + [rows[0]]]
for field, value in [('disposition', 'Ready'), ('purpose', 'two-hour forecast'), ('evidence', ''), ('checked_utc', 'yesterday')]:
    changed = deepcopy(rows)
    next(r for r in changed if r['route'] == 'current JSON')[field] = value
    bad.append(changed)
for changed in bad:
    try:
        validate(changed)
    except ValueError:
        pass
    else:
        raise AssertionError('invalid disposition table accepted')

def replay(versions, cutoff):
    eligible = [(a, b) for a, b in versions if pair(a, b, cutoff) is not None]
    if not eligible:
        return None
    a, b = max(eligible, key=lambda records: max(time(r['received']) for r in records))
    return pair(a, b, cutoff)

correction = (dict(m, received=later, value=-8), dict(w, received=later))
assert replay([(m,w), correction], c) == (-5,400)
assert replay([correction], c) is None
for receipt in (None, later):
    assert replay([(dict(m,received=receipt), w)], c) is None
assert replay([(m,w)], '2027-01-10T02:00:00Z') is None
assert replay([(m,dict(w,source='different spacecraft'))], c) is None
assert replay([(m,w), correction], c) == replay([(m,w)], c)
print('PASS route parity, negative tables, same-observation late correction and two-hour expiry')
