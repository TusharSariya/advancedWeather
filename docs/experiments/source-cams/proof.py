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

# Synthetic extension keeps the original single-record proof unchanged.
import csv
from copy import deepcopy
root = Path(__file__).parent
keys = ('source', 'route', 'product_version', 'access')
header = 'source,route,product_version,access,disposition,purpose,reconsideration,checked_utc,evidence'.split(',')
original = list(csv.DictReader((root / 'routes.csv').open()))
with (root / 'dispositions.csv').open() as stream:
    reader = csv.DictReader(stream)
    assert reader.fieldnames == header
    recommendations = list(reader)

def validate(rows):
    identities = [tuple(r[k] for k in keys) for r in rows]
    expected = [tuple(r[k] for k in keys) for r in original]
    if len(set(expected)) != len(expected) or len(set(identities)) != len(identities) or set(identities) != set(expected):
        raise ValueError('route coverage')
    for r in rows:
        if set(r) != set(header) or not all(isinstance(v, str) and v.strip() for v in r.values()):
            raise ValueError('blank or extra fields')
        if r['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('disposition')
        if r['route'] == 'charts' and (r['disposition'], r['purpose']) != ('Rejected', 'numerical column AOD'):
            raise ValueError('chart is not numeric export')
        datetime.strptime(r['checked_utc'], '%Y-%m-%d')
validate(recommendations)
validate(list(reversed(recommendations)))
bad_tables = [recommendations[:-1], recommendations + [recommendations[0]]]
for field, value in [('disposition', 'Ready'), ('evidence', ' '), ('source', 'other')]:
    changed = deepcopy(recommendations)
    changed[0][field] = value
    bad_tables.append(changed)
changed = deepcopy(recommendations)
next(r for r in changed if r['route'] == 'charts')['disposition'] = 'Keep'
bad_tables.append(changed)
for table in bad_tables:
    try:
        validate(table)
    except ValueError:
        pass
    else:
        raise AssertionError('invalid recommendations accepted')

def compare(rows, cutoff):
    chosen = []
    for site in ('St Johns', 'Whitbourne'):
        candidates = [r for r in rows if r.get('site') == site
                      and r.get('product') == 'cams-global-atmospheric-composition-forecasts'
                      and r.get('cycle') == 'synthetic-cycle'
                      and r['valid'] == '2027-01-10T02:00:00Z'
                      and 0 < r['lead_hours'] <= 120]
        record = select(candidates, cutoff)
        if record is None:
            return []
        chosen.append(record)
    return chosen

early = [dict(a, site=site, product='cams-global-atmospheric-composition-forecasts',
              cycle='synthetic-cycle') for site in ('St Johns', 'Whitbourne')]
late = [dict(r, received=b['received'], revision=2, value=.25) for r in early]
assert compare(early, f['cutoff']) == early
assert compare(early + late, f['cutoff']) == early
assert compare(early + late, b['received']) == late
assert compare(list(reversed(early + late)), f['cutoff']) == early
assert compare(early[:1], f['cutoff']) == []
for changes in [dict(received=None), dict(received=b['received']), dict(site='other'),
                dict(product='reanalysis'), dict(cycle='unknown'), dict(wavelength_nm=None),
                dict(valid='2027-01-10T03:00:00Z', lead_hours=15),
                dict(run='2027-01-04T12:00:00Z', lead_hours=134)]:
    assert compare([dict(r, **changes) for r in early], f['cutoff']) == []
assert compare(early + late, f['cutoff']) == early
print('PASS route parity and negatives, two-site identity, stale horizon and replay')
