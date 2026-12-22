"""Independent offline PROJ check of retained horizontal registration."""
import json
import os
from pathlib import Path
import subprocess
import shutil
import math

root=Path(__file__).resolve().parents[4]
record=json.loads((root/'poc/map/web/src/extensions/m4-terrain/evidence.json').read_text())[0]
cell=record['terrain_cell']
assert cell['horizontal_reference']=='EPSG:3979'
assert cell['resolution_m']==[1,1]
corners=cell['footprint_projected']
env=dict(os.environ,PROJ_NETWORK='OFF')
cs2cs=shutil.which('cs2cs')
if cs2cs is None:
    raise SystemExit('cs2cs unavailable. Add your installed PROJ command-line tools to PATH and rerun this offline check.')
def transform(source,target,points):
    result=subprocess.check_output([cs2cs,source,target,'-f','%.10f'],
        input=''.join(f'{a} {b}\n' for a,b in points),text=True,env=env)
    values=[list(map(float,line.split()))[:2] for line in result.splitlines()]
    assert len(values)==len(points) and all(math.isfinite(v) for row in values for v in row)
    return values
# EPSG:4326 authority axis order is latitude, longitude.
anchor=transform('EPSG:4326','EPSG:3979',[(record['latitude'],record['longitude'])])[0]
x,y=anchor
assert min(p[0] for p in corners)<x<max(p[0] for p in corners)
assert min(p[1] for p in corners)<y<max(p[1] for p in corners)
geographic=transform('EPSG:3979','EPSG:4326',corners)
roundtrip=transform('EPSG:4326','EPSG:3979',geographic)
assert max(math.dist(a,b) for a,b in zip(corners,roundtrip))<0.0001
# Reversing the geographic axes must not pass the footprint check.
wrong=transform('EPSG:4326','EPSG:3979',[(record['longitude'],record['latitude'])])[0]
assert not (min(p[0] for p in corners)<wrong[0]<max(p[0] for p in corners) and min(p[1] for p in corners)<wrong[1]<max(p[1] for p in corners))
print(json.dumps(dict(anchor_projected=anchor,corner_latitude_longitude=geographic,
    anchor_to_projected_center_m=math.dist(anchor,[2970508.5,864983.5]),
    scope='Horizontal mathematical registration only; epoch and survey accuracy unverified'),indent=2))
