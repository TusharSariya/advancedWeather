"""Offline research checks, not a production horizon adapter."""
import json
import math
from pathlib import Path
ROOT = Path(__file__).parent

def normalize(rows):
    result = {}
    for row in rows:
        if row.get('H_hor') is None:
            raise ValueError('unknown height')
        a = (row['A'] + 180) % 360
        if a in result and result[a] != row['H_hor']:
            raise ValueError('conflicting endpoint')
        result[a] = row['H_hor']
    if set(result) != {i * 7.5 for i in range(48)}:
        raise ValueError('missing bearings')
    return result

def difference(surface, terrain, valid, datum):
    return None if not valid or datum is None or surface is None or terrain is None else surface-terrain

records = json.loads((ROOT/'profiles.json').read_text())
for r in records:
    assert r['status'] == 200
    rows = r['response']['outputs']['horizon_profile']
    n = normalize(rows)
    assert len(rows) == 49 and rows[0]['A'] == -180 and rows[-1]['A'] == 180
    for broken in [rows[1:-1], rows[:5]+rows[6:], rows[:-1]+[{'A':180,'H_hor':999}]]:
        try: normalize(broken)
        except ValueError: pass
        else: raise AssertionError('bad profile accepted')
    print(r['site'], '48 unique bearings; range', min(n.values()), max(n.values()))
assert [(a+180)%360 for a in [-180,-90,0,90,180]] == [0,90,180,270,0]
assert (359 + ((1-359+180)%360-180)/2)%360 == 0
# Synthetic narrow obstacle between 0 and 7.5 degree samples.
coarse = {i*7.5:0 for i in range(48)}
actual = lambda a: 10 if 3 <= a <= 4 else 0
assert all(actual(a)==h for a,h in coarse.items())
assert actual(3.5)>5>coarse[0]
angle = math.degrees(math.atan2(10,100))
assert angle > 5
near_shift=math.degrees(math.atan2(3,10))
far_shift=math.degrees(math.atan2(3,10000))
assert near_shift>16 and far_shift<0.018
assert difference(None,0,True,'CGVD2013') is None
assert difference(10,0,False,'CGVD2013') is None
assert difference(10,0,True,None) is None
assert difference(0,0,True,'CGVD2013') == 0
print(f'PASS: negatives, north wrap, narrow false clear, rise {angle:.6f} deg; 3 m lateral shift near/far {near_shift:.6f}/{far_shift:.6f} deg')
