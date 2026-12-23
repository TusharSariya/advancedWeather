"""Offline WeatherNext 3 hourly precipitation adapter. No acquisition side effects."""
import json
import math
import sqlite3
from m4.cache import CacheError
from datetime import datetime, timedelta, timezone

SOURCE = 'wx652-wn3-precipitation'
FIELD = 'total_precipitation_1hr_mean'

def stamp(value):
    d = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if d.tzinfo is None:
        raise ValueError('timezone required')
    return d.astimezone(timezone.utc)

def convert(record, valid):
    """Convert a qualified retained native-hour snapshot to the map contract."""
    target = stamp(valid)
    if record['field'] != FIELD or record['units'] != 'm' or record['statistic'] != 'mean':
        raise ValueError('wrong precipitation product')
    if stamp(record['valid']) != target or stamp(record['intervalStart']) != target-timedelta(hours=1):
        raise ValueError('wrong accumulation interval')
    if stamp(record['initialization']) >= target:
        raise ValueError('invalid lead')
    stamp(record['receipt'])
    cells=[]
    seen=set()
    for c in record['cells']:
        if c['index'] in seen or not (-180<=c['lon']<=180 and -90<=c['lat']<=90):
            raise ValueError('invalid grid')
        seen.add(c['index'])
        v=c['value']
        value=v*1000 if type(v) in (float,int) and math.isfinite(v) and v>=0 else None
        cells.append(dict(c,value=value))
    if not cells or not set(record['sites'].values()).issubset(seen):
        raise ValueError('missing towns')
    return dict(cells=cells,sites=record['sites'],receipt=record['receipt'],valid=target.isoformat(),
                initialization=record['initialization'],source='WeatherNext 3',units='mm',
                statistic='provider ensemble mean',field=FIELD,intervalStart=record['intervalStart'],
                intervalEnd=target.isoformat())

def grid_at(field,valid,*,reader=None):
    if field!='precipitation':
        return dict(why='Unsupported WeatherNext 3 field')
    try:
        from m4.cache import CAMPAIGN_CACHE, Key
        from m4.aurora import Reader
        c=reader if reader is not None else Reader(CAMPAIGN_CACHE)
        target=stamp(valid)
        init='2026-12-22T00:00:00+00:00'
        lead=(target-stamp(init)).total_seconds()/3600
        if not lead.is_integer() or not 1<=lead<=360:
            return dict(why='WeatherNext 3 precipitation is not cached for this hour')
        rec=c.get(Key(SOURCE,init,target.isoformat(),'statistics-v1','mean','precipitation','surface','0p1','avalon'))
        if rec is None:
            return dict(why='WeatherNext 3 precipitation cache missing or expired')
        data=json.loads(rec['payload'])
        block=(int(lead)-1)//48
        prefix='zarr/predictions.zarr/'
        fields=[prefix+'zarr.json']+[prefix+'res_0p1/'+n+'/c/0None' for n in ('init_time','lead_time','lat','lon','is_processed','max_lead_hours')]
        shard=prefix+'res_0p1/'+FIELD+'/c/26064/'+str(block)+'/3/8bytes='
        raw=c.catalogue(source='wx652-wn3-statistics')
        keys=[row['key'] for row in raw if row['key']['field'] in fields or row['key']['field'].startswith(shard)]
        if len(keys)!=9 or len({k['field'] for k in keys})!=9 or not set(fields).issubset({k['field'] for k in keys}):
            raise ValueError('missing parent metadata')
        parents=[c.get(Key(**key)) for key in keys]
        if any(p is None for p in parents):
            raise ValueError('expired parent')
        if not {p['digest'] for p in parents if p['key']['field']!=fields[0]}.issubset(data['parents']):
            raise ValueError('incompatible parent')
        result=convert(dict(data,receipt=max(p['receipt'] for p in parents)),valid)
        result['parentReceipts']=[dict(field=p['key']['field'],receipt=p['receipt'],digest=p['digest']) for p in parents]
        result['expires']=min(rec['expires'],*(p['expires'] for p in parents))
        result.update(release=rec['key']['release'], revision=rec['key']['revision'],
                      digest=rec['digest'], recordReceipt=rec['receipt'])
        return result
    except (ValueError,KeyError,TypeError,OverflowError,CacheError,sqlite3.Error,OSError):
        return dict(why='WeatherNext 3 precipitation record unavailable or incompatible')

def grid(field,hour):
    if type(hour) is not int or not 0<=hour<=3:
        return dict(why='Unsupported replay hour')
    return grid_at(field,f'2026-12-23T0{hour}:00:00Z')
