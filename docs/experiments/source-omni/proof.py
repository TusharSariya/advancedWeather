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
