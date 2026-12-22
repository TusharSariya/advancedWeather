"""Root operator CLI: derive local JSON once, no provider calls."""
import json
from dataclasses import replace
from m4.cache import campaign_cache, Key
from .decode import decode

KEY=Key('ecmwf-ifs','2026-12-22T00:00:00Z','2026-12-23T00:00:00Z','dec22-00-oper-fc','control','tcc','sfc','regular_ll_0p25','two-public-anchors')

def project():
    cache=campaign_cache()
    raw=cache.get(KEY)
    if raw is None: raise ValueError('verified capture missing')
    points=decode(raw['payload'])
    baseline={'st-johns':67.725,'whitbourne':95.5}
    for p in points:
        p['hrdpsReference']=baseline[p['site']]
        p['differencePoints']=p['value']-baseline[p['site']]
    result=dict(status='retained-capture',valid=KEY.valid,initialization=KEY.initialization,
                release=None,receipt=raw['receipt'],member='control',points=points,
                attribution='Adapted from ECMWF IFS forecast data, CC BY 4.0',
                limitation='One shared hour, nearest cells on different grids; no forecast skill or historical release verification.')
    return cache.acquire(replace(KEY,field='tcc-points'),rights=raw['rights'],expires=raw['expires'],
                         fetch=lambda: json.dumps(result,allow_nan=False).encode())

if __name__=='__main__':
    result=project()
    print(json.dumps({'digest':result['digest'],'bytes':len(result['payload'])}))
