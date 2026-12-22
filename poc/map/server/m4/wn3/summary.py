"""Read retained Google summary arrays locally, preserving masks and provenance."""
import ast
import json
import math
import struct
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from m4.cache import campaign_cache, Key, CacheError
from . import FIELDS

STATS = ('mean', 'p10', 'p50', 'p90')
BANDS = [f+'_'+s for f in FIELDS for s in STATS]


def decode(payload):
    if len(payload) > 1048576 or payload[:8] != b'\x93NUMPY\x01\x00':
        raise ValueError('unsupported array')
    size = struct.unpack('<H', payload[8:10])[0]
    header = ast.literal_eval(payload[10:10+size].decode('ascii').strip())
    names = BANDS + [b+'_1' for b in BANDS]
    if header != dict(descr=[(n,'<f4') for n in names], fortran_order=False, shape=(21,26)):
        raise ValueError('array schema mismatch')
    raw = payload[10+size:]
    if len(raw) != 546*64*4:
        raise ValueError('array size mismatch')
    return list(struct.iter_unpack('<64f', raw))


def view(valid, field, statistic):
    if field not in FIELDS or statistic not in STATS:
        return {'status':'unavailable','cells':[]}
    try:
        instant = datetime.fromisoformat(valid.replace('Z','+00:00'))
        if instant.utcoffset() != timedelta(0):
            raise ValueError('UTC required')
        cache=campaign_cache()
        entries=cache.catalogue(source='wn3-access-460')
        for h in range(24,28):
            candidates=[r for r in entries if r['key']['field']=='meta-'+str(h)]
            if len(candidates)!=1:
                continue
            meta=cache.get(Key(**candidates[0]['key']))
            if meta is None:
                continue
            j=json.loads(meta['payload'])
            props=j['properties']
            init=datetime.fromisoformat(props['start_time'].replace('Z','+00:00'))
            if props['forecast_hour']!=h or init+timedelta(hours=h)!=instant:
                continue
            expected_asset='projects/gcp-public-data-weathernext/assets/weathernext_3_0_0_0p1deg/'+init.strftime('%Y%m%d%H%M')+'_'+instant.strftime('%Y%m%d%H%M')
            if j['name']!=expected_asset or datetime.fromisoformat(props['end_time'].replace('Z','+00:00'))!=instant:
                raise ValueError('asset or valid time mismatch')
            if meta['rights']['attribution']!=expected_asset:
                raise ValueError('metadata attribution mismatch')
            grids={b['id']:b['grid'] for b in j['bands']}
            expected={'crsCode':'EPSG:4326','dimensions':{'width':3600,'height':1801},
                      'affineTransform':{'scaleX':.1,'translateX':-180.05,'scaleY':-.1,'translateY':90.05}}
            if any(grids[b]!=expected for b in BANDS):
                raise ValueError('unsupported grid')
            records=[r for r in entries if r['key']['field']=='summary-'+str(h)]
            if len(records)!=1:
                raise ValueError('missing array')
            record=cache.get(Key(**records[0]['key']))
            if record is None:
                raise ValueError('expired array')
            if record['rights']['attribution']!=expected_asset:
                raise ValueError('pixel attribution mismatch')
            receipts=[datetime.fromisoformat(r['receipt'].replace('Z','+00:00')) for r in (meta,record)]
            if any(t.utcoffset()!=timedelta(0) or t<init or t.timestamp()>time.time() for t in receipts):
                raise ValueError('receipt invalid')
            if any(not math.isfinite(r['expires']) or r['expires']<=time.time() for r in (meta,record)):
                raise ValueError('expired')
            rows=decode(record['payload'])
            idx=BANDS.index(field+'_'+statistic)
            cloud=field.endswith('cloud_cover')
            cells=[]
            for i,row in enumerate(rows):
                value,mask=row[idx],row[idx+32]
                if mask not in (0.,1.):
                    raise ValueError('invalid mask')
                value=value if mask and math.isfinite(value) else None
                if cloud and value is not None:
                    if not 0<=value<=1: raise ValueError('invalid cloud fraction')
                    value*=100
                y,x=divmod(i,26)
                cells.append(dict(index=i,lat=48.5-y*.1,lon=-54.5+x*.1,value=value))
            return dict(status='available',source='WeatherNext 3 experimental precomputed summaries',
                        field=field,statistic=statistic,units='%' if cloud else ('K' if 'temperature' in field else 'm/s'),
                        valid=instant.isoformat(),initialization=init.isoformat(),release=None,
                        receipt=record['receipt'],digest=record['digest'],expires=min(record['expires'],meta['expires']),metadataDigest=meta['digest'],
                        attribution='Google WeatherNext 3 via Earth Engine',membersAvailable=False,
                        cells=cells,sites={'st-johns':9*26+18,'whitbourne':11*26+9})
    except (CacheError,ValueError,KeyError,TypeError,IndexError,SyntaxError,UnicodeError,struct.error,AttributeError,sqlite3.Error):
        pass
    return {'status':'unavailable','cells':[]}
