"""Offline cross-contract trace; not a provider adapter or imagery validation."""
import copy
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / 'poc/map/server'))
from m3.scans import select
from m3.motion import measure, sample_coordinates

model = ROOT / 'poc/map/web/src/extensions/m3-satellite/model.ts'
js = f"""import {{scans,cutoff,selectScan,local}} from {json.dumps(model.as_uri())};
console.log(JSON.stringify({{scans, cutoff, local:local(cutoff), cases:[
selectScan(cutoff), selectScan(cutoff,scans.slice(1)),
selectScan('2026-12-23T01:32:00Z'),selectScan('2026-12-23T01:33:00Z'),
selectScan('2026-12-23T01:51:00Z')]}}));"""
ui = json.loads(subprocess.check_output(['node', '--experimental-strip-types', '--input-type=module', '-e', js], text=True))
assert ui['cutoff'] == '2026-12-23T01:30:00Z'
# Adapt only metadata for comparison; never invent image arrays or registration.
records = [dict(id=s['id'], evidence='synthetic', start=s['start'], end=s['end'],
                received_at=s['receipt'], channel='C13', revision=1,
                footprint=[-54,47,-52,48], quality_mask={'47.56,-52.71':0,'47.42,-53.55':0})
           for s in ui['scans']]
trace = []
cases = [('earlier',ui['cutoff'],records,'earlier'),
         ('gap',ui['cutoff'],records[1:],None),
         ('before_receipt','2026-12-23T01:32:00Z',records,'earlier'),
         ('received','2026-12-23T01:33:00Z',records,'delayed'),
         ('expired','2026-12-23T01:51:00Z',records,None)]
for i,(name,cutoff,rows,expected) in enumerate(cases):
    view = ui['cases'][i]
    assert (view['scan']['id'] if view['scan'] else None) == expected
    for site in [(47.56,-52.71),(47.42,-53.55)]:
        result = select(rows,cutoff,'C13',site,900)
        actual = result['scan']['id'] if result['status']=='available' else None
        assert actual == expected
        assert result['cutoff_local'].startswith('2026-12-22T22:')
        if actual:
            assert result['age_seconds'] == view['age']*60
        trace.append(dict(case=name,site=site,selected=actual,reason=result['reason'],local=result['cutoff_local']))
a,b = json.loads((ROOT/'docs/experiments/m3/motion/fixture.json').read_text())
motion = measure(a,b,'2026-12-22T22:12:00Z')
assert (motion['dx_cells'],motion['dy_cells']) == (2,0)
overhead = sample_coordinates(motion,1,90)
low = sample_coordinates(motion,1,10)
assert overhead['second_scan_xy'] == [2,3]
assert abs(low['east_range_km']-5.671281819617709) < 1e-9
late = copy.deepcopy(b); late['received_at']='2026-12-22T22:13:00Z'
assert measure(a,late,'2026-12-22T22:12:00Z')['reason']=='not_yet_available'
assert measure(a,None,'2026-12-22T22:12:00Z')['reason']=='missing_scan'
assert sample_coordinates({'status':'withheld'},1,10) is None
print(json.dumps(dict(evidence='local simulation; separate motion control',scans=trace,
                     motion=motion,overhead=overhead,low_elevation=low),indent=2))
