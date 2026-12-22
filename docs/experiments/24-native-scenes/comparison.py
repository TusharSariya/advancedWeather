"""Derived comparisons from retained coordinates, no provider/cache access."""
import json
import math
from pathlib import Path

def ecef(lat,lon,m,h=0):
    lat,lon=map(math.radians,(lat,lon));a,b=m['semi_major_axis'],m['semi_minor_axis']
    n=a/math.sqrt(1-(1-b*b/a/a)*math.sin(lat)**2)
    return ((n+h)*math.cos(lat)*math.cos(lon),(n+h)*math.cos(lat)*math.sin(lon),(n*b*b/a/a+h)*math.sin(lat))

def geodetic(p,m):
    x,y,z=p;a,b=m['semi_major_axis'],m['semi_minor_axis'];e=1-b*b/a/a;rho=math.hypot(x,y);lat=math.atan2(z,rho*(1-e))
    for _ in range(15):
        n=a/math.sqrt(1-e*math.sin(lat)**2);h=rho/math.cos(lat)-n
        lat=math.atan2(z,rho*(1-e*n/(n+h)))
    return math.degrees(lat),math.degrees(math.atan2(y,x)),h

def shift(lat,lon,height,m):
    ground=ecef(lat,lon,m);sat=ecef(0,m['longitude_of_projection_origin'],m,m['perspective_point_height'])
    lo,hi=0.,.01
    for _ in range(60):
        t=(lo+hi)/2;p=tuple(g+t*(s-g) for g,s in zip(ground,sat))
        if geodetic(p,m)[2]<height:lo=t
        else:hi=t
    clat,clon,h=geodetic(p,m)
    base=ecef(clat,clon,m);delta=[v-g for v,g in zip(base,ground)];phi,lam=map(math.radians,(lat,lon))
    east=-math.sin(lam)*delta[0]+math.cos(lam)*delta[1]
    north=-math.sin(phi)*math.cos(lam)*delta[0]-math.sin(phi)*math.sin(lam)*delta[1]+math.cos(phi)*delta[2]
    return dict(height_m=height,cloud_subpoint=[clat,clon],east_km=east/1000,north_km=north/1000,local_horizontal_km=math.hypot(east,north)/1000,target_flat_east_km=height/1000/math.tan(math.radians(10)))

def build(objects):
    if len(objects) != 9:
        raise ValueError('three complete groups required')
    starts = {o['metadata']['time_coverage_start'] for o in objects}
    if len(starts) != 3:
        raise ValueError('three unique scan starts required')
    for start in starts:
        group = [o for o in objects if o['metadata']['time_coverage_start'] == start]
        if len(group) != 3 or sorted(o['field'] for o in group) != ['ACM','CMI','HT']:
            raise ValueError('incomplete or duplicate product group')
        reference = group[0]
        for o in group:
            if o['metadata']['platform_ID'] != 'G19' or o['projection'] != reference['projection']:
                raise ValueError('platform or projection mismatch')
        for o in group:
            if o['field'] == 'ACM':
                if o['quality']['flag_values'] != [0,1,2,3,4,5,6] or o['quality']['flag_meanings'] != 'good_quality_qf bad_quality_qf space_qf spare spare spare degraded_quality_qf':
                    raise ValueError('unexpected ACM quality semantics')
                if o['flags']['flag_values'] != [0,1,2,3] or o['flags']['flag_meanings'] != 'clear probably_clear probably_cloudy cloudy':
                    raise ValueError('unexpected ACM class semantics')
            if o['field'] == 'HT':
                if o['quality']['flag_values'] != [0,1,2,3,4] or o['quality']['flag_meanings'] != 'good_quality_qf marginal_quality_qf retrieval_attempted_qf bad_quality_qf opaque_retrieval_qf':
                    raise ValueError('unexpected HT quality semantics')
                height = o['site']['value']
                if o['units'] != 'm' or o['site']['dqf'] != 0 or type(height) not in (int,float) or not math.isfinite(height) or not 0 <= height <= 30000:
                    raise ValueError('no measured shift: invalid HT, units or quality')
    result=[]
    for ht in [o for o in objects if o['field']=='HT']:
        start=ht['metadata']['time_coverage_start'];group=[o for o in objects if o['metadata']['time_coverage_start']==start]
        acm=next(o for o in group if o['field']=='ACM');m=ht['projection'];lat,lon=acm['site']['lat_lon']
        height=ht['site']['value']
        masks=[['unknown' if p['dqf']!=0 or p['value'] is None else {0:'clear',1:'probably_clear',2:'probably_cloudy',3:'cloudy'}.get(p['value'],'unknown') for p in row] for row in acm['grid_5x5']]
        result.append(dict(utc=start,scan_end=max(o['metadata']['time_coverage_end'] for o in group),assumption='coarse nearest HT applied to apparent CMI/ACM site pixel; not same footprint',height_m=height,mask_5x5=masks,lower_layers='unknown',confidence='native categorical flags; uncalibrated',angular_sectors=[dict(azimuth_deg=[85,95],elevation_deg=[5,15],classification='unknown',reason='no cloud-base/opacity or target-ray classification')],shifts=[shift(lat,lon,h,m) for h in (0,100,500,1000,2000,6000,height,10000,14000)]))
    return result

if __name__=='__main__':
    p=Path(__file__).parent
    print(json.dumps(build(json.loads((p/'native-evidence.json').read_text())['objects']),indent=2,allow_nan=False))
