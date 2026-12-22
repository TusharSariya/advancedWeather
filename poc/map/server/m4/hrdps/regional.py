"""Read-only native grid samples from retained HRDPS objects."""
import math
from datetime import datetime
from m4.aurora import Reader
from m4.cache import CAMPAIGN_CACHE
from . import plan, key, decode

def decode_region(raw,item):
    import eccodes as ec
    field=item['field'];valid=key(item).valid
    decoded=decode(raw['payload'],item)
    h=ec.codes_new_from_message(raw['payload'])
    try:
        values=ec.codes_get_values(h)
        missing=ec.codes_get(h,'missingValue')
        import numpy as np
        lat=ec.codes_get_array(h,'latitudes')
        lon=(ec.codes_get_array(h,'longitudes')+180)%360-180
        indices=np.flatnonzero((lat>=46.8)&(lat<=48)&(lon>=-54.2)&(lon<=-52.6))
        # Retain a regular subset of native rows and columns for bounded rendering.
        indices=indices[((indices//2540)%4==0)&((indices%2540)%4==0)]
        cells={}
        for index in indices:
            value=float(values[index])
            cells[int(index)]=dict(index=int(index),lat=float(lat[index]),lon=float(lon[index]),value=value if math.isfinite(value) and value!=missing else None)
        return dict(cells=list(cells.values()),units={'TMP':'K','DPT':'K','RH':'%','WIND':'m/s'}[field],field=field,valid=valid,receipt=raw['receipt'],digest=raw['digest'],source='HRDPS',points=decoded['points'])
    finally: ec.codes_release(h)


def derived(item):
    from dataclasses import replace
    return replace(key(item),region='regional-samples',revision='m4-regional-v1')

def project(cache):
    import json
    for item in plan():
        if item['field']=='APCP':continue
        raw=cache.get(key(item))
        if raw is None:raise ValueError('raw capture missing')
        result=decode_region(raw,item)
        result.update(rawKey=key(item).normalized(),rawRights=raw['rights'],rawExpires=raw['expires'])
        cache.acquire(derived(item),rights=raw['rights'],expires=raw['expires'],fetch=lambda:json.dumps(result,allow_nan=False).encode())

def region(field, valid, cutoff, cache=None):
    import json,time
    def stamp(s):
        d=datetime.fromisoformat(s.replace('Z','+00:00'))
        if d.tzinfo is None:raise ValueError('timezone required')
        return d.timestamp()
    if stamp(cutoff)>time.time():raise ValueError('future cutoff')
    item=next((i for i in plan() if i['field']==field and field!='APCP' and stamp(key(i).valid)==stamp(valid)),None)
    if item is None:raise ValueError('unsupported field or hour')
    cache=cache or Reader(CAMPAIGN_CACHE)
    stored=cache.get(derived(item),cutoff=cutoff)
    raw=cache.get(key(item),cutoff=cutoff)
    if stored is None or raw is None:raise ValueError('projection unavailable')
    result=json.loads(stored['payload'])
    if (result['digest'],result['receipt'],result['rawRights'],result['rawExpires'],result['rawKey'])!=(raw['digest'],raw['receipt'],raw['rights'],raw['expires'],key(item).normalized()):raise ValueError('raw binding mismatch')
    if stored['rights']!=raw['rights'] or stored['expires']!=raw['expires']:raise ValueError('projection rights changed')
    expected={'TMP':'K','DPT':'K','RH':'%','WIND':'m/s'}[field]
    if result['source']!='HRDPS' or result['field']!=field or result['units']!=expected or stamp(result['valid'])!=stamp(valid):raise ValueError('identity mismatch')
    cells=result['cells']
    if not isinstance(cells,list) or len(cells)!=165 or len({v['index'] for v in cells})!=165:raise ValueError('grid shape mismatch')
    for v in cells:
        if type(v['index']) is not int or not 0<=v['index']<2540*1290 or not 46.8<=v['lat']<=48 or not -54.2<=v['lon']<=-52.6:raise ValueError('grid bounds mismatch')
        if v['value'] is not None and (type(v['value']) not in (int,float) or not math.isfinite(v['value'])):raise ValueError('invalid value')
    result={k:result[k] for k in ('source','field','valid','units','receipt','digest','cells')}
    result['projectionReceipt']=stored['receipt']
    return result

if __name__=='__main__':
    import argparse
    from m4.cache import campaign_cache
    parser=argparse.ArgumentParser()
    parser.add_argument('--project',action='store_true',required=True)
    parser.parse_args()
    project(campaign_cache())
    print('Projected twelve retained frames without provider access')
