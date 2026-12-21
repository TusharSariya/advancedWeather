import json
from pathlib import Path
from datetime import datetime
if not __debug__:
    raise RuntimeError("Assertions required")
F=json.loads(Path(__file__).with_name("fixture.json").read_text())
def stamp(t):
    return datetime.fromisoformat(t.replace("Z","+00:00"))
def choose(rows,cutoff):
    usable=[r for r in rows if r["received"] and stamp(r["received"])<=stamp(cutoff) and r["role"]=="numeric" and r["variable"]=="surface_pm25" and r["units"]=="µg/m³" and r["level"]=="surface" and r["statistic"]=="1h_mean" and r["value"] is not None]
    return max(usable,key=lambda r:r["revision"]) if usable else None
def fallback(status,cache,cutoff):
    if status not in ("unavailable","over_quota"):
        raise ValueError("Unknown failure")
    return choose(cache,cutoff)
a=F["record"]
b=dict(a,id="B",revision=2,received="2027-01-10T00:10:00Z",value=30)
assert choose([a,b],F["cutoff"])==a
assert choose([b,a],b["received"])==b
assert (a["value"],a["level"],a["statistic"])==(12,"surface","1h_mean")
for key,value in [("role","map"),("variable","optical_depth"),("received",None),("level","column"),("value",None),("statistic",None)]:
    assert choose([dict(a,**{key:value})],F["cutoff"]) is None
for status in ("unavailable","over_quota"):
    assert fallback(status,[a,b],F["cutoff"])==a
    assert fallback(status,[b],F["cutoff"]) is None
assert a["published"] is None
print("PASS: surface statistic, display, column, missing, revision and fallback")
import runpy
P=Path(__file__).parent/"datamart"
recipe=runpy.run_path(str(P/"recipes.py"))
obj=recipe["read_sidecar"](P/"native-example.json")
assert obj["level"]=="EAtm" and obj["lead_hours"]==3
request=json.loads((P/"request.json").read_text())
assert request["method"]=="GET" and request["path"].endswith(obj["filename"])
try:
    recipe["decode_local"]("absent.grib2")
except ValueError:
    pass
else:
    raise AssertionError("Opt-in gate failed")
assert 0<=int(request["path"].split("/")[-2])<=72
print("PASS native request, sidecar and opt-in checks")
availability = runpy.run_path(str(Path(__file__).with_name('availability_check.py')))
availability['check'](choose, stamp, a)
