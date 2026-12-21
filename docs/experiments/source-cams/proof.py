import json
from pathlib import Path
from datetime import datetime, timedelta
if not __debug__:
    raise RuntimeError("Run without -O")
f=json.loads(Path(__file__).with_name("fixture.json").read_text())
a=f["record"]
def instant(s):
    return datetime.fromisoformat(s.replace("Z","+00:00"))
def select(rows,cutoff):
    valid=[r for r in rows if r["received"] is not None and instant(r["received"])<=instant(cutoff) and r["complete"] and r["variable"]=="total_aerosol_optical_depth" and r["wavelength_nm"]==550 and r["units"]=="1" and r["value"] is not None and instant(r["run"])+timedelta(hours=r["lead_hours"])==instant(r["valid"])]
    return max(valid,key=lambda r:r["revision"],default=None)
def fallback(status,cache,cutoff):
    if status not in ("unavailable","over_quota"):
        raise ValueError(status)
    return select(cache,cutoff)
b=dict(a,id="B",received="2027-01-10T00:10:00Z",revision=2,value=.25)
assert select([a,b],f["cutoff"])==a
assert select([a,b],b["received"])==b
assert (a["value"],a["wavelength_nm"],a["units"],a["lead_hours"])==(.12,550,"1",14)
for key,value in [("wavelength_nm",None),("units","kg m-3"),("variable","surface_pm25"),("received",None),("complete",False),("value",None)]:
    assert select([dict(a,**{key:value})],f["cutoff"]) is None
for status in ("unavailable","over_quota"):
    assert fallback(status,[a,b],f["cutoff"])==a
    assert fallback(status,[b],f["cutoff"]) is None
assert a["published"] is None
print("PASS value, wavelength, units, lead, cutoff, unknown and fallback")
import runpy
recipe=runpy.run_path(str(Path(__file__).parent/'ads/recipes.py'))
assert recipe['retrieve']('unused')["variable"]==["total_aerosol_optical_depth_550nm"]
samples=json.loads((Path(__file__).parent/'ads/examples.json').read_text())
assert samples[1]['value']['links'][0]['rel']=='monitor'
assert samples[2]['value']['title']
print("PASS offline SDK recipe and named native examples")
by_id={x['id']:x['value'] for x in samples}
inspect=recipe['inspect_result']
assert inspect(by_id['completed'],by_id['file-result'],240)['file:size']==240
assert inspect(by_id['running'],by_id['file-result'],240) is None
assert inspect(by_id['failed'],by_id['result-error'],0) is None
assert inspect(by_id['completed'],by_id['file-result'],239) is None
print("PASS pending, failed, complete and truncated result gates")
