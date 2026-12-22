"""Read-only native grid samples from retained HRDPS objects."""
import math
from datetime import datetime
from m4.aurora import Reader
from m4.cache import CAMPAIGN_CACHE
from . import plan, key, decode

def region(field, valid, cutoff):
    import eccodes as ec
    def stamp(s):
        d=datetime.fromisoformat(s.replace('Z','+00:00'))
        if d.tzinfo is None: raise ValueError('timezone required')
        return d.timestamp()
    import time
    c=stamp(cutoff)
    if c>time.time(): raise ValueError('future cutoff')
    item=next((i for i in plan() if i['field']==field and field!='APCP' and stamp(key(i).valid)==stamp(valid)),None)
    if item is None: raise ValueError('unsupported field or hour')
    raw=Reader(CAMPAIGN_CACHE).get(key(item))
    if raw is None or stamp(raw['receipt'])>c: raise ValueError('unavailable before cutoff')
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
