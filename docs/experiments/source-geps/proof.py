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
