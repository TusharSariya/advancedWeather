"""Read retained native WorldCover cells with no provider transport."""
import ast
import json
import math
import struct
from m4.aurora import Reader
from m4.cache import CAMPAIGN_CACHE, Key
SITES={'st-johns':(-52.71,47.56),'whitbourne':(-53.55,47.42)}
def decode(payload):
    if payload[:8]!=b'\x93NUMPY\x01\x00':raise ValueError('NPY version')
    length=struct.unpack_from('<H',payload,8)[0]
    header=ast.literal_eval(payload[10:10+length].decode('ascii'))
    if header!={'descr':[('Map','|u1'),('Map_1','<f4')],'fortran_order':False,'shape':(401,401)}:raise ValueError('NPY layout')
    if len(payload)!=10+length+401*401*5:raise ValueError('NPY length')
    return payload[10+length:]
def view(site,bearing=0):
    if site not in SITES or not math.isfinite(bearing):raise ValueError('selection')
    reader=Reader(CAMPAIGN_CACHE)
    rows=reader.catalogue(source='worldcover-470')
    def record(field):
        keys=[Key(**r['key']) if isinstance(r['key'],dict) else Key(**json.loads(r['key'])) for r in rows if (r['key'] if isinstance(r['key'],dict) else json.loads(r['key']))['field']==field]
        if len(keys)!=1:raise ValueError('missing or ambiguous record')
        result=reader.get(keys[0])
        if not result:raise ValueError('expired record')
        return result
    meta=record('metadata');raw=record(site)
    asset=json.loads(meta['payload'])['assets'][0]
    if asset['id']!='ESA/WorldCover/v200/2021':raise ValueError('edition')
    grid=asset['bands'][0]['grid'];tr=grid['affineTransform']
    if grid['crsCode']!='EPSG:4326' or tr!={'scaleX':1/12000,'translateX':-180,'scaleY':-1/12000,'translateY':84}:raise ValueError('grid')
    props=asset['properties'];legend=dict(zip(props['Map_class_values'],props['Map_class_names']))
    data=decode(raw['payload']);lon,lat=SITES[site];x=round((lon+180)*12000)-200;y=round((84-lat)*12000)-200
    def cell(col,row):
        value,mask=struct.unpack_from('<Bf',data,(row*401+col)*5)
        if not math.isfinite(mask) or not 0<=mask<=1:raise ValueError('mask')
        west=-180+(x+col)/12000;north=84-(y+row)/12000
        return dict(row=row,col=col,code=value if mask>0 and value in legend else None,label=legend.get(value,'Unknown') if mask>0 else 'Masked',mask=mask,bounds=[west,north-1/12000,west+1/12000,north])
    angle=math.radians(bearing%360);ray=[]
    # Spherical true-bearing destinations, sampled every 50 m; no grid-angle shortcut.
    for distance in range(0,1001,50):
        delta=distance/6371000;phi=math.radians(lat)
        target_lat=math.asin(math.sin(phi)*math.cos(delta)+math.cos(phi)*math.sin(delta)*math.cos(angle))
        target_lon=math.radians(lon)+math.atan2(math.sin(angle)*math.sin(delta)*math.cos(phi),math.cos(delta)-math.sin(phi)*math.sin(target_lat))
        col=math.floor((math.degrees(target_lon)+180)*12000+1e-7)-x
        row=math.floor((84-math.degrees(target_lat))*12000+1e-7)-y
        if not (0<=col<401 and 0<=row<401):break
        ray.append(dict(cell(col,row),distanceM=distance))
    counts={};masked=0
    for value,mask in struct.iter_unpack('<Bf',data):
        if not math.isfinite(mask) or not 0<=mask<=1:raise ValueError('mask')
        if mask<=0:masked+=1
        else:counts[str(value)]=counts.get(str(value),0)+1
    return dict(site=site,edition=2021,source='ESA WorldCover v200',attribution='ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) / CC BY 4.0',receipt=raw['receipt'],digest=raw['digest'],expires=min(raw['expires'],meta['expires']),legend=legend,colors=dict(zip(props['Map_class_values'],props['Map_class_palette'])),counts=counts,masked=masked,sourceRequests=0,center=cell(200,200),ray=ray,bearing=bearing%360,coverage=[-180+x/12000,84-(y+401)/12000,-180+(x+401)/12000,84-y/12000],limitation='Native categorical pixels. True bearing sampled every 50 m to 1 km; unsampled intervening cells are unknown. Nominal 10 m product; native grid 1/12000 degree. Mask is availability, not classification confidence. Land cover does not establish height, obstruction or legal access.')
