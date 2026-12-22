"""Explicit bounded HRDPS operator plan. Imports and plan never fetch."""
from datetime import datetime, timedelta, timezone
from m4.cache import Key, campaign_cache, manual_acquire
from m4.budget import campaign_ledger

RUN = datetime(2026, 12, 22, tzinfo=timezone.utc)
FIELDS = {'TMP': 'AGL-2m', 'DPT': 'AGL-2m', 'RH': 'AGL-2m', 'WIND': 'AGL-10m', 'APCP': 'Sfc'}
PRODUCT = 'm4-462-hrdps-20261222-00'
LIMIT = 8 * 1024**2

def plan():
    return [dict(field=field, level=level, lead=lead, url=f'https://dd.weather.gc.ca/20261222/WXO-DD/model_hrdps/continental/2.5km/00/{lead:03d}/20261222T00Z_MSC_HRDPS_{field}_{level}_RLatLon0.0225_PT{lead:03d}H.grib2') for field, level in FIELDS.items() for lead in (24,25,26)]

def key(item):
    return Key('HRDPS', RUN.isoformat(), (RUN+timedelta(hours=item['lead'])).isoformat(), '1', 'deterministic', item['field'], item['level'], 'hrdps-continental', 'full-grid')

def acquire(rights, expires):
    """Only explicit operator invocation; shared ledger never reset."""
    cache, ledger = campaign_cache(), campaign_ledger()
    items = plan()
    ledger.open_product(PRODUCT, attempts=15, bytes_limit=15*LIMIT, seconds=180)
    results = []
    for item in items:
        result = manual_acquire(cache, key(item), url=item['url'], allowlist=[x['url'] for x in items], rights=rights, expires=expires, byte_limit=LIMIT, product=PRODUCT, ledger=ledger)
        qualified = decode(result['payload'], item)
        results.append(dict(qualified=qualified, field=item['field'], lead=item['lead'], digest=result['digest'], receipt=result['receipt'], bytes=len(result['payload'])))
    return results

def decode(payload, item):
    """Qualify a complete single message and independently read both public anchors."""
    import eccodes as ec
    if len(payload)<20 or payload[:4]!=b'GRIB' or payload[7]!=2 or payload[-4:]!=b'7777' or int.from_bytes(payload[8:16],'big')!=len(payload):
        raise ValueError('partial or malformed GRIB2')
    h = ec.codes_new_from_message(payload)
    try:
        names = 'dataDate dataTime validityDate validityTime parameterCategory parameterNumber typeOfLevel level units stepType startStep endStep gridType Ni Nj'.split()
        meta = {name: ec.codes_get(h,name) for name in names}
        expected = {'TMP':(0,0,'K'), 'DPT':(0,6,'K'), 'RH':(1,1,'%'), 'WIND':(2,1,'m s**-1'), 'APCP':(1,8,'kg m**-2')}[item['field']]
        if (meta['parameterCategory'],meta['parameterNumber'],meta['units']) != expected:
            raise ValueError('unqualified field or units')
        valid=RUN+timedelta(hours=item['lead'])
        if (meta['dataDate'],meta['dataTime'],meta['validityDate'],meta['validityTime']) != (20261222,0,int(valid.strftime('%Y%m%d')),int(valid.strftime('%H%M'))):
            raise ValueError('stale or mismatched run')
        if meta['endStep'] != item['lead'] or meta['gridType'] != 'rotated_ll' or (meta['Ni'],meta['Nj']) != (2540,1290):
            raise ValueError('unqualified lead or geometry')
        surface=item['field']=='APCP'
        if (meta['typeOfLevel'],meta['level']) != (('surface',0) if surface else ('heightAboveGround',10 if item['field']=='WIND' else 2)):
            raise ValueError('unqualified level')
        if meta['stepType'] != ('accum' if surface else 'instant') or meta['startStep'] != (0 if surface else item['lead']):
            raise ValueError('unqualified accumulation interval')
        points={}
        values=ec.codes_get_values(h)
        for name,lat,lon in [('stjohns',47.56,-52.71),('whitbourne',47.42,-53.55)]:
            point=ec.codes_grib_find_nearest(h,lat,lon)[0]
            value=float(point['value'])
            import math
            if not math.isfinite(value) or value==ec.codes_get(h,'missingValue') or value != float(values[point['index']]):
                raise ValueError('missing or independent point mismatch')
            points[name]=dict(value=value,index=int(point['index']),lat=float(point['lat']),lon=float(point['lon']))
        return dict(metadata=meta,points=points,release=None,initialization=RUN.isoformat(),valid=valid.isoformat())
    finally:
        ec.codes_release(h)
