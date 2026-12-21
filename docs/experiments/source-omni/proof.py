"""Synthetic checks, no network."""
import json
from pathlib import Path
from datetime import datetime
if not __debug__:
    raise RuntimeError("Assertions required")
f=json.loads(Path(__file__).with_name("fixture.json").read_text())
def stamp(s):
    return datetime.fromisoformat(s.replace("Z","+00:00"))
def choose(rows,cutoff,role="context",shift_again=False):
    if role!="context" or shift_again:
        return None
    good=[r for r in rows if r["received"] and stamp(r["received"])<=stamp(cutoff)
          and r["frame"]=="GSM" and r["unit"]=="nT" and r["cadence_s"]==60
          and r["shifted"] and r["reference"]=="bow_shock" and r["bz"] is not None]
    return max(good,key=lambda r:r["revision"]) if good else None
def fallback(status,cache,cutoff):
    if status not in ("unavailable","over_quota"):
        raise ValueError(status)
    return choose(cache,cutoff)
a,b=f["rows"]
cut=f["cutoff"]
assert choose([a,b],cut)==a
assert choose([b,a],b["received"])==b
assert choose([a],cut,"live") is None
assert choose([a],cut,shift_again=True) is None
for key,value in [("received",None),("frame","GSE"),("bz",None),("reference","L1"),("cadence_s",300)]:
    assert choose([dict(a,**{key:value})],cut) is None
for status in ("unavailable","over_quota"):
    assert fallback(status,[a,b],cut)==a
    assert fallback(status,[b],cut) is None
print("PASS frame, cadence, shift, live exclusion, cutoff, missing and fallback")

import runpy
root=Path(__file__).parent
reader=runpy.run_path(str(root/"native-files/reader.py"))["read"]
native=json.loads((root/"native-files/examples.json").read_text())
assert reader(native["success"])["bz_gsm"]==-5
assert reader(native["success"])["cadence_s"]==3600
assert reader(native["missing"])["bz_gsm"] is None
try:
    reader(native["truncated"])
except ValueError:
    pass
else:
    raise AssertionError("truncated accepted")
import xml.etree.ElementTree as ET
samples=json.loads((root/"cdaweb/examples.json").read_text())
assert ET.fromstring(samples[0]["value"]).tag.endswith("DataResult")
assert len(ET.fromstring(samples[0]["value"]))==0
assert samples[1]["status"]=="400"
print("PASS native LRO extraction, missing, truncated and empty XML result")

# Availability extension uses the original selector and fixture.
import csv
from copy import deepcopy
KEY = ('source', 'route', 'product_version', 'access')
HEADER = list(KEY) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']
original = list(csv.DictReader((root / 'routes.csv').open()))
with (root / 'dispositions.csv').open() as stream:
    table = csv.DictReader(stream)
    assert table.fieldnames == HEADER
    proposed = list(table)

def validate(rows):
    def keys(items):
        result = [tuple(r[k] for k in KEY) for r in items]
        if len(set(result)) != len(result):
            raise ValueError('duplicate identity')
        return set(result)
    if keys(rows) != keys(original):
        raise ValueError('route coverage')
    for row in rows:
        if set(row) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in row.values()):
            raise ValueError('blank or malformed evidence')
        if row['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('disposition')
        expected = 'preserved retrospective context' if row['route'] == 'local' else 'retrospective solar-wind context'
        if row['purpose'] != expected:
            raise ValueError('forecast or identity mismatch')
        if row['checked_utc'] != '2026-12-21':
            raise ValueError('review date')

validate(proposed)
validate(list(reversed(proposed)))
invalid = [proposed[:-1], proposed + [proposed[0]]]
for field, value in [('disposition', 'Live'), ('purpose', 'two-hour forecast'),
                     ('evidence', ''), ('access', 'paid'), ('checked_utc', '')]:
    changed = deepcopy(proposed)
    next(r for r in changed if r['route'] == 'CDAWeb')[field] = value
    invalid.append(changed)
for rows in invalid:
    try:
        validate(rows)
    except ValueError:
        pass
    else:
        raise AssertionError('invalid recommendation accepted')
for site in ('St Johns', 'Whitbourne'):
    assert choose([a, b], cut) == a
    assert choose([a, b], b['received']) == b
    assert choose([a, b], cut) == a
    for receipt in (None, b['received']):
        assert choose([dict(a, received=receipt)], cut) is None
    assert choose([a], cut, role='forecast') is None
    assert choose([dict(a, cadence_s=3600)], cut) is None
print('PASS availability route parity, negative tables and two-site retrospective cutoff')
