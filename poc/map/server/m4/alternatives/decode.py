"""Offline ecCodes GRIB2 total-cloud extraction. No networking."""
from . import ANCHORS

def decode(payload, regional=False):
    import eccodes as ec
    handle = ec.codes_new_from_message(payload)
    try:
        expected = {'edition': 2, 'paramId': 164, 'dataDate': 20261222,
                    'dataTime': 0, 'endStep': 24, 'startStep': 24,
                    'validityDate': 20261223, 'validityTime': 0,
                    'centre': 'ecmf', 'stepType': 'instant', 'marsType': 'fc',
                    'marsStream': 'oper', 'gridType': 'regular_ll', 'Ni': 1440, 'Nj': 721}
        for name, value in expected.items():
            if ec.codes_get(handle, name) != value:
                raise ValueError('unexpected GRIB identity: '+name)
        if ec.codes_get(handle, 'typeOfLevel') != 'entireAtmosphere' or ec.codes_get(handle, 'level') != 0:
            raise ValueError('entire-atmosphere level 0 required')
        if ec.codes_get(handle, 'units') not in ('(0 - 1)', '1'):
            raise ValueError('fraction units required')
        if regional:
            import math
            cells=[]
            for i,p in enumerate(ec.codes_grib_get_data(handle)):
                lon=(p['lon']+180)%360-180
                if 46 <= p['lat'] <= 49 and -55 <= lon <= -51:
                    value=float(p['value'])
                    cells.append(dict(index=i,lat=p['lat'],lon=lon,value=value*100 if math.isfinite(value) and 0<=value<=1 else None))
            if len(cells)!=221: raise ValueError('regional grid coverage mismatch')
            return cells
        result=[]
        for site, anchor in ANCHORS.items():
            p=ec.codes_grib_find_nearest(handle, *anchor)[0]
            value=float(p['value'])
            if not 0 <= value <= 1:
                raise ValueError('missing or invalid cloud fraction')
            result.append(dict(site=site, anchor=anchor, value=value*100,
                               gridPoint=[p['lat'],p['lon']], distanceKm=p['distance'], gridIndex=p['index']))
        return result
    finally:
        ec.codes_release(handle)
