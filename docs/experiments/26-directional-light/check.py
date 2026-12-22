"""Offline synthetic research example; no provider data or sky-brightness model."""
import csv
import math
from pathlib import Path

ROOT = Path(__file__).parent
R = 6371.0088

def destination(lat, lon, bearing, km):
    p, l, b, d = map(math.radians, (lat, lon, bearing, km / R * 180 / math.pi))
    q = math.asin(math.sin(p)*math.cos(d)+math.cos(p)*math.sin(d)*math.cos(b))
    return math.degrees(q), math.degrees(l+math.atan2(math.sin(b)*math.sin(d)*math.cos(p), math.cos(d)-math.sin(p)*math.sin(q)))

def geometry(site, point):
    p, q = map(math.radians, (site[0], point[0]))
    dl = math.radians(point[1]-site[1])
    a = math.sin((q-p)/2)**2+math.cos(p)*math.cos(q)*math.sin(dl/2)**2
    distance = 2*R*math.asin(math.sqrt(min(1, a)))
    bearing = math.degrees(math.atan2(math.sin(dl)*math.cos(q), math.cos(p)*math.sin(q)-math.sin(p)*math.cos(q)*math.cos(dl))) % 360
    return bearing, distance

def sector(bearing, center):
    return -45 <= (bearing-center+180)%360-180 < 45

# Rounded public-area reference points, not setup positions or access claims.
SITES = {'coastal': (47.52, -52.62), 'inland': (47.36, -53.28)}
# Same synthetic source geography for both sites; arbitrary radiance-like values.
SOURCES = [dict(id=name, point=destination(*SITES['coastal'], bearing, km),
                baseline=value, recent=value*factor, area_km2=area,
                mask=mask, age_days=age)
           for name, bearing, km, value, factor, area, mask, age in [
               ('north-wrap',359,3,10,1.2,0.2,'valid',0),
               ('town',315,12,30,0.8,0.4,'valid',0),
               ('gap-fill',320,18,8,1.1,0.3,'gap-filled',17),
               ('snow',135,4,100,1,0.2,'snow',0),
               ('sea-vessel',130,22,15,3,0.1,'transient',0),
               ('away',135,8,1,1.5,0.2,'valid',0),
               ('saturated',300,7,999,1,0.2,'saturated',0)]]

def glare(blocked, lamp_known=True):
    return {"direct_relative": (0.0 if blocked else 1.0) if lamp_known else None,
            "scattered": None, "confidence": "synthetic" if lamp_known else "unknown"}

def rows():
    out=[]
    for site, pos in SITES.items():
        for window in ('baseline','recent'):
            for center in (0,90,180,270):
                for low, high in ((0,10),(10,50),(50,100)):
                    selected=[s for s in SOURCES if sector(geometry(pos,s['point'])[0],center) and low <= geometry(pos,s['point'])[1] < high]
                    usable=[s for s in selected if s['mask'] in ('valid','gap-filled')]
                    total=sum(s[window]*s['area_km2'] for s in usable)
                    out.append(dict(site=site,window=window,sector_center_deg=center,distance_km=f'{low}-{high}',source_area_proxy=round(total,6),provenance=';'.join(s['id'] for s in usable) or 'none',excluded=';'.join(s['id']+':'+s['mask'] for s in selected if s not in usable) or 'none',gap_age_days=';'.join(str(s['age_days']) for s in usable if s['mask']=='gap-filled') or 'none',ground_state='no-ground-measurement',local_lamps='unknown'))
    return out

def check():
    assert sector(359,0) and sector(1,0) and not sector(45,0)
    b,d=geometry(SITES['coastal'],SOURCES[0]['point'])
    assert abs(b-359)<1e-8 and abs(d-3)<1e-8
    data=rows()
    assert any(r['gap_age_days']=='17' for r in data)
    assert any('snow:snow' in r['excluded'] for r in data)
    assert all(r['local_lamps']=='unknown' for r in data)
    # Terrain changes direct glare only. Scattered term is unmodelled, never zeroed.
    assert glare(False)["direct_relative"] == 1.0
    assert glare(True)["direct_relative"] == 0.0
    assert glare(True)["scattered"] is None
    assert glare(True, False)["direct_relative"] is None
    for site in SITES:
        for window in ('baseline','recent'):
            # Conservation across all disjoint angular/distance bins in this fixture.
            assert abs(sum(r['source_area_proxy'] for r in data if r['site']==site and r['window']==window)-sum(s[window]*s['area_km2'] for s in SOURCES if s['mask'] in ('valid','gap-filled')))<1e-8
    print('PASS: north wrap, geometry, age, masks, unknown lamps, glare scenario, conservation')
    with (ROOT/'direction-distance.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=data[0],lineterminator="\n"); w.writeheader(); w.writerows(data)
    for site in SITES:
        for window in ('baseline','recent'):
            print(site,window,{c:round(sum(r['source_area_proxy'] for r in data if r['site']==site and r['window']==window and r['sector_center_deg']==c),3) for c in (0,90,180,270)})

if __name__ == '__main__':
    check()
