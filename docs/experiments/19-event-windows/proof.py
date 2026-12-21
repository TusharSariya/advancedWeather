"""Offline proposed rule semantics; no forecast or calibrated probabilities."""
import json
import math
from pathlib import Path
from datetime import datetime

ROOT = Path(__file__).parent

def union(intervals, session):
    out = []
    for a, b in sorted(intervals):
        if b < a:
            raise ValueError('reversed interval')
        a, b = max(a, session[0]), min(b, session[1])
        if a >= b:
            continue
        if out and a <= out[-1][1]:
            out[-1][1] = max(b, out[-1][1])
        else:
            out.append([a, b])
    return out

def duration(intervals, session, required, continuous=False):
    spans = union(intervals, session)
    seconds = [b-a for a,b in spans]
    return (max(seconds, default=0) if continuous else sum(seconds)) >= required

def contact(t, session, quality, cadence_s=0, tolerance_s=1):
    if not session[0] <= t < session[1]:
        return 'fail:outside_session'
    if quality is None or cadence_s > tolerance_s:
        return 'unknown:contact_quality'
    return 'pass' if quality else 'fail:blocked_limb'

def planet(detect, sharpness, detail=False):
    evidence = sharpness if detail else detect
    return 'unknown' if evidence is None else ('pass' if evidence else 'fail')

def gate(totality, ephemeris=True, weather=True, limb=True):
    if totality is False:
        return 'fail:outside_totality'
    for value, reason in [(ephemeris, 'missing_ephemeris'), (weather, 'missing_weather'), (limb, 'blocked_limb')]:
        if value is None:
            return 'unknown:' + reason
        if value is False:
            return 'fail:' + reason
    return 'unknown:grazing_path' if totality is None else 'pass'

def count(events, session, threshold):
    accepted = {identity for identity,t,ok in events if session[0] <= t < session[1] and ok}
    return len(accepted) >= threshold

def inside(p, polygon):
    x,y = p
    hit = False
    for a,b in zip(polygon, polygon[1:] + polygon[:1]):
        if (a[1] > y) != (b[1] > y):
            if x < (b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]:
                hit = not hit
    return hit

def distance(p,a,b):
    # Local equirectangular km metric, sufficient for deliberately distant points.
    scale = math.cos(math.radians(p[1]))
    a = ((a[0]-p[0])*111.2*scale, (a[1]-p[1])*111.2)
    b = ((b[0]-p[0])*111.2*scale, (b[1]-p[1])*111.2)
    dx,dy = b[0]-a[0],b[1]-a[1]
    if dx == 0 and dy == 0:
        return math.hypot(*a)
    f = max(0,min(1,-(a[0]*dx+a[1]*dy)/(dx*dx+dy*dy)))
    return math.hypot(a[0]+f*dx,a[1]+f*dy)

def main():
    f = json.loads((ROOT/'examples.json').read_text())
    rows = f['historical_path']['rows']
    polygon = [r['north_lon_lat'] for r in rows] + [r['south_lon_lat'] for r in reversed(rows)]
    for case in f['historical_path']['points']:
        assert inside(case['lon_lat'],polygon) == case['totality']
        margin = min(distance(case['lon_lat'],a,b) for a,b in zip(polygon,polygon[1:]+polygon[:1]))
        assert margin > 20
        assert gate(case['totality']) == case['expected']
        print(f"PASS: {case['id']} {case['expected']}; boundary distance {margin:.1f} km")
    runs = f['runs_seconds']
    assert not duration(runs, [0,900],600,True)
    assert duration(runs,[0,900],600)
    assert union([[0,360],[300,660]],[0,900]) == [[0,660]]
    assert not duration([[0,360],[0,360]],[0,900],600)
    assert duration([[0,360],[360,720]],[0,900],600,True)
    assert not duration(runs,[300,800],600)
    assert not duration([], [0,900], 600)
    try:
        union([[10,0]],[0,900])
        raise AssertionError('bad interval accepted')
    except ValueError:
        pass
    assert contact(0,[0,10],True)=='pass'
    assert contact(10,[0,10],True)=='fail:outside_session'
    assert contact(5,[0,10],False)=='fail:blocked_limb'
    assert contact(5,[0,10],True,60)=='unknown:contact_quality'
    assert planet(True,False)=='pass'
    assert planet(True,False,True)=='fail'
    assert planet(True,None,True)=='unknown'
    assert gate(True,ephemeris=None)=='unknown:missing_ephemeris'
    assert gate(True,weather=None)=='unknown:missing_weather'
    assert gate(True,limb=False)=='fail:blocked_limb'
    assert gate(None)=='unknown:grazing_path'
    assert count([('a',0,True),('a',1,True),('b',9,True)],[0,10],2)
    assert not count([('a',0,True),('a',1,True),('b',10,True)],[0,10],2)
    # Actual availability is a separate field, never inferred from valid time.
    assert datetime.fromisoformat(f['schema_example']['available_at']) > datetime.fromisoformat(f['schema_example']['decision_at'])
    print('PASS: continuous, accumulated, overlap, clipping, contacts, planet, missing inputs, counts, late availability')

if __name__ == '__main__':
    main()
