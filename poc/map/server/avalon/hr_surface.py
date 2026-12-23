"""Native retained HRDPS surface cells. No transport in this module."""
import math
import copy
import threading
from collections import OrderedDict
_DECODED=OrderedDict()
_DECODE_LOCK=threading.Lock()
_GEOMETRY={}
from datetime import datetime, timedelta
from m4.aurora import Reader
from m4.cache import CAMPAIGN_CACHE, CacheError
from m4.hrdps import RUN, key

FIELDS={'cloud':('TCDC','Sfc',6,1,'%'),'wind':('WIND','AGL-10m',2,1,'m/s'),'humidity':('RH','AGL-2m',1,1,'%'),'temperature':('TMP','AGL-2m',0,0,'K')}

def vector(speed,direction):
    if speed is None or not math.isfinite(speed) or speed<0:return None,None
    if speed==0:return 0.,0.
    if direction is None or not math.isfinite(direction) or not 0<=direction<=360:return None,None
    a=math.radians(direction)
    return -speed*math.sin(a),-speed*math.cos(a)

def decode(raw,field,lead,run=RUN):
    identity=(raw["digest"],field,lead,run.isoformat())
    with _DECODE_LOCK:
        hit = _DECODED.get(identity)
        if hit is not None:
            _DECODED.move_to_end(identity)
    if hit is not None:
        return copy.deepcopy(hit)
    result = _decode(raw, field, lead, run)
    with _DECODE_LOCK:
        _DECODED[identity] = result
        _DECODED.move_to_end(identity)
        if len(_DECODED) > 16:
            _DECODED.popitem(last=False)
    return copy.deepcopy(result)

def _decode(raw,field,lead,run=RUN):
    import eccodes as ec
    import numpy as np
    payload=raw['payload']
    if payload[:4]!=b'GRIB' or payload[-4:]!=b'7777' or payload[7]!=2 or int.from_bytes(payload[8:16],'big')!=len(payload):raise ValueError('Malformed GRIB')
    h=ec.codes_new_from_message(payload)
    try:
        code,level,cat,num,unit=FIELDS[field] if field!='direction' else ('WDIR','AGL-10m',2,0,'Degree true')
        valid=run+timedelta(hours=lead)
        expected={'discipline':0,'parameterCategory':cat,'parameterNumber':num,'dataDate':int(run.strftime('%Y%m%d')),'dataTime':int(run.strftime('%H%M')),'validityDate':int(valid.strftime('%Y%m%d')),'validityTime':int(valid.strftime('%H%M')),'typeOfLevel':'surface' if field=='cloud' else 'heightAboveGround','level':0 if field=='cloud' else 10 if level=='AGL-10m' else 2,'stepType':'instant','endStep':lead,'startStep':lead,'gridType':'rotated_ll','Ni':2540,'Nj':1290}
        if any(ec.codes_get(h,k)!=v for k,v in expected.items()):raise ValueError('Field, run or geometry mismatch')
        units=ec.codes_get(h,'units')
        if units not in {'cloud':('%','unknown'),'temperature':('K',),'humidity':('%',),'wind':('m s**-1',),'direction':('Degree true','degree','degrees','deg')}[field]:raise ValueError('Unqualified units '+units)
        geometry=tuple(ec.codes_get(h,k) for k in ('latitudeOfSouthernPoleInDegrees','longitudeOfSouthernPoleInDegrees','angleOfRotationInDegrees','latitudeOfFirstGridPointInDegrees','longitudeOfFirstGridPointInDegrees','iDirectionIncrementInDegrees','jDirectionIncrementInDegrees','scanningMode'))
        if geometry not in _GEOMETRY:
            lat=ec.codes_get_array(h,'latitudes');lon=(ec.codes_get_array(h,'longitudes')+180)%360-180
            ids=np.flatnonzero((lat>=46.56)&(lat<=47.99)&(lon>=-54.14)&(lon<=-52.03))
            sites={n:int(ec.codes_grib_find_nearest(h,a,b)[0]['index']) for n,a,b in [('stjohns',47.56,-52.71),('whitbourne',47.42,-53.55)]}
            cells=[]
            for i in ids:
                i=int(i);v=None
                # Corner is the average of adjacent native centres, in this small region.
                corners=[]
                for dx,dy in [(-1,-1),(1,-1),(1,1),(-1,1)]:
                    q=[i,i+dx,i+dy*2540,i+dx+dy*2540]
                    corners.append([float(np.mean(lon[q])),float(np.mean(lat[q]))])
                cells.append(dict(index=i,lat=float(lat[i]),lon=float(lon[i]),value=v,corners=corners))
            _GEOMETRY[geometry]=(cells,sites)
        cells,sites=copy.deepcopy(_GEOMETRY[geometry])
        values=ec.codes_get_values(h);missing=ec.codes_get(h,'missingValue')
        for c in cells:
            v=float(values[c['index']]);c['value']=v if math.isfinite(v) and v!=missing else None
        return cells,sites,geometry
    finally:ec.codes_release(h)

def grid_at(field,valid,cache=None):
    try:
        if field not in FIELDS:return dict(why='Unsupported HRDPS field')
        dt=datetime.fromisoformat(valid.replace('Z','+00:00'))
        if dt.tzinfo is None:raise ValueError('UTC time required')
        lead=(dt-RUN).total_seconds()/3600
        if lead!=int(lead) or not 0<=lead<=48:return dict(why='HRDPS native hour not retained')
        lead=int(lead);code,level,_,_,units=FIELDS[field];cache=cache or Reader(CAMPAIGN_CACHE)
        raw=cache.get(key(dict(field=code,level=level,lead=lead)))
        if raw is None:return dict(why='HRDPS capture missing or expired')
        cells,sites,geometry=decode(raw,field,lead);parents=[raw]
        directionReason=None
        if field=='wind':
            direction=cache.get(key(dict(field='WDIR',level=level,lead=lead)))
            directions={}
            if direction:
                dc,ds,dg=decode(direction,'direction',lead)
                if ds!=sites or dg!=geometry or [c['index'] for c in dc]!=[c['index'] for c in cells]:raise ValueError('Wind grid mismatch')
                directions={c['index']:c['value'] for c in dc};parents.append(direction)
            else:directionReason='Direction missing or expired; speed remains available'
            for c in cells:c['u'],c['v']=vector(c['value'],directions.get(c['index']))
        return dict(cells=cells,sites=sites,units=units,source='HRDPS',field=field,valid=dt.isoformat(),initialization=RUN.isoformat(),receipt=max(p['receipt'] for p in parents),expires=min(p['expires'] for p in parents),statistic='deterministic',revision=raw['key']['revision'],release=raw['key']['release'],parents=[dict(digest=p['digest'],receipt=p['receipt'],release=p['key']['release']) for p in parents],directionReason=directionReason,geometry='Native rotated grid; corner averages of adjacent centres')
    except (ValueError,KeyError,TypeError,CacheError):return dict(why='HRDPS source record failed qualification')

def grid(field,hour):
    if type(hour)!=int or hour not in range(4):return dict(why='Unsupported hour')
    return grid_at(field,(RUN+timedelta(hours=24+hour)).isoformat())
