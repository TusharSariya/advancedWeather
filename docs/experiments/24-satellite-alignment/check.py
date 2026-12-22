"""Offline spherical diagnostic; not native ABI navigation or measured cloud evidence."""
import json
import math
from pathlib import Path

R = 6371.0
SAT = 42164.16

def dot(a, b):
    return sum(x*y for x, y in zip(a, b))

def unit(lat, lon):
    lat, lon = map(math.radians, (lat, lon))
    return (math.cos(lat)*math.cos(lon), math.cos(lat)*math.sin(lon), math.sin(lat))

def correction(height, lat=47.56, lon=-52.71):
    """Intersect apparent surface pixel's satellite ray with elevated sphere.

    Returns physical cloud displacement toward satellite in km, not apparent
    displacement away from satellite. Constant-radius approximation only.
    """
    if not 0 <= height <= 20:
        raise ValueError('height outside diagnostic range')
    s = tuple(SAT*x for x in unit(0, -75))
    p = tuple(R*x for x in unit(lat, lon))
    d = tuple(x-y for x, y in zip(p, s))
    aa, bb = dot(d, d), 2*dot(s, d)
    cc = dot(s, s)-(R+height)**2
    t = (-bb-math.sqrt(bb*bb-4*aa*cc))/(2*aa)
    cloud = tuple(x+t*y for x, y in zip(s, d))
    angle = math.acos(max(-1, min(1, dot(p, cloud)/(R*(R+height)))))
    zenith = math.degrees(math.acos(dot(tuple(x-y for x,y in zip(s,p)), unit(lat,lon))/math.sqrt(dot(d,d))))
    return R*angle, zenith

def target_range(height, elevation):
    if height < 0 or not 0 < elevation <= 90:
        raise ValueError('invalid layer or elevation')
    return height/math.tan(math.radians(elevation))

def classify(retrieved, valid, dqf, cloud, high=False):
    # dqf==0 is an explicit synthetic convention, not a universal ABI code.
    if not retrieved or not valid or dqf != 0 or cloud not in ('clear', 'cloudy'):
        return {'class': 'unknown', 'confidence': 'unmeasured', 'low_layer': 'unknown'}
    return {'class': cloud, 'confidence': 'unmeasured', 'low_layer': 'unknown' if high else 'not_resolved'}

def main():
    assert abs(target_range(2,10)-11.3425636)<1e-6
    assert abs(target_range(2,90))<1e-10
    assert correction(0)[0]<1e-3
    assert correction(10)[0]>correction(2)[0]>0
    assert correction(2,0,-75)[0]<1e-3
    for args in [(False,True,0,'clear'),(True,False,0,'clear'),(True,True,None,'clear'),(True,True,1,'clear')]:
        assert classify(*args)['class']=='unknown'
    assert classify(True,True,0,'cloudy',True)['low_layer']=='unknown'
    rows=[]
    for scene, heights in [('day_low',[0.5,1,2]),('night_fog_candidate',[0.1,0.5,1]),('high_cloud',[6,10,14])]:
        for h in heights:
            shift, zenith=correction(h)
            rows.append(dict(scene=scene,height_km=h,parallax_toward_satellite_km=round(shift,4),satellite_zenith_deg=round(zenith,4),target_elevation_deg=10,target_bearing_deg=90,target_east_km=round(target_range(h,10),4)))
    output={'evidence':'synthetic diagnostic only','utc':'2026-12-21T00:00:00Z','grid':{'lat':[47.56], 'lon':[-52.71], 'mask':[['unknown']]},'angular_sectors':[{'azimuth_deg':[85,95],'elevation_deg':[5,15],'class':'unknown','confidence':'unmeasured'}], 'comparisons':rows}
    path=Path(__file__).with_name('diagnostic.json')
    rendered=json.dumps(output,indent=2)+'\n'
    if path.exists():
        assert path.read_text()==rendered, 'retained diagnostic differs'
    else:
        path.write_text(rendered)
    print('PASS geometry, failed retrieval, invalid/missing quality, hidden layer, retained output')

if __name__=='__main__':
    main()
