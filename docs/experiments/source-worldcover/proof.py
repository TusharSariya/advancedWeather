"""Synthetic local sidecar checks. No network or GeoTIFF parsing."""
import json
import runpy
from pathlib import Path
from datetime import datetime
P=Path(__file__).parent
LEGEND={10:'Tree cover',20:'Shrubland',30:'Grassland',40:'Cropland',50:'Built-up',60:'Bare / sparse vegetation',70:'Snow and ice',80:'Permanent water bodies',90:'Herbaceous wetland',95:'Mangroves',100:'Moss and lichen'}
def interpret(row, cutoff='2027-01-10T00:00:00Z'):
    if 'canopy_height' in row: raise ValueError('Class code cannot supply canopy height')
    t=row['first_received']
    if t is None or datetime.fromisoformat(t)>datetime.fromisoformat(cutoff): return None
    c=row['class_code']
    if c==row['nodata']: return None
    if c not in LEGEND: raise ValueError('Unknown class')
    return (LEGEND[c],row['epoch'],row['edition'])
def main():
    r=json.loads((P/'fixture.json').read_text())
    assert interpret(r)==('Tree cover',2021,'v200')
    assert interpret(dict(r,class_code=0)) is None
    assert interpret(dict(r,first_received=None)) is None
    assert interpret(dict(r,first_received='2027-01-10T00:10:00Z')) is None
    for change in ({'class_code':12},{'canopy_height':10}):
        try: interpret(dict(r,**change))
        except ValueError: pass
        else: raise AssertionError('invalid accepted')
    # Unavailable/over-quota primary uses only already-received same-edition cache.
    assert interpret(r)==interpret(dict(r,site=[-53.55,47.42]))
    assert interpret(dict(r,first_received=None)) is None
    assert r['provider_published'] is None and r['quality'] is None
    runpy.run_path(str(P/'availability_check.py'))['check'](interpret, r)
    print('PASS synthetic legend, epoch, nodata, height rejection, late/unknown receipt and cache fallback')
if __name__=='__main__':main()
