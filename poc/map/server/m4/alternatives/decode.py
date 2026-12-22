"""Offline ecCodes GRIB2 total-cloud extraction. No networking."""
from . import ANCHORS

def decode(payload):
    import eccodes as ec
    handle = ec.codes_new_from_message(payload)
    try:
        expected = {'edition': 2, 'paramId': 164, 'dataDate': 20261222,
                    'dataTime': 0, 'endStep': 24}
        for name, value in expected.items():
            if ec.codes_get(handle, name) != value:
                raise ValueError('unexpected GRIB identity: '+name)
        if ec.codes_get(handle, 'typeOfLevel') != 'surface':
            raise ValueError('surface required')
        if ec.codes_get(handle, 'units') not in ('(0 - 1)', '1'):
            raise ValueError('fraction units required')
        result=[]
        for site, anchor in ANCHORS.items():
            p=ec.codes_grib_find_nearest(handle, *anchor)[0]
            value=float(p['value'])
            if not 0 <= value <= 1:
                raise ValueError('missing or invalid cloud fraction')
            result.append(dict(site=site, anchor=anchor, value=value*100,
                               gridPoint=[p['lat'],p['lon']], distanceKm=p['distance']))
        return result
    finally:
        ec.codes_release(handle)
