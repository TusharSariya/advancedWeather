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
