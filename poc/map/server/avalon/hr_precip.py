"""Read-only HRDPS hourly liquid-water equivalent from retained accumulations."""
from datetime import datetime, timedelta, timezone
import math
from functools import lru_cache
import sqlite3
import threading
from collections import OrderedDict
from m4.cache import CAMPAIGN_CACHE, CacheError
from m4.aurora import Reader
from m4.hrdps import key, RUN

def qualify(meta, lead):
    expected = dict(edition=2, discipline=0, parameterCategory=1, parameterNumber=8,
                    tablesVersion=4, localTablesVersion=1, centre='cwao',
                    typeOfLevel='surface', level=0, stepType='accum', startStep=0,
                    endStep=lead, typeOfStatisticalProcessing=1, gridType='rotated_ll',
                    Ni=2540, Nj=1290, dataDate=20261222, dataTime=0)
    valid=RUN+timedelta(hours=lead)
    expected.update(validityDate=int(valid.strftime('%Y%m%d')),validityTime=int(valid.strftime('%H%M')))
    if any(meta.get(k)!=v for k,v in expected.items()) or meta.get('units') not in ('unknown','kg m**-2'):
        raise ValueError('Unqualified precipitation metadata')

def difference(a,b):
    if a is None or b is None:return None
    if not all(math.isfinite(v) and v>=0 for v in (a,b)) or b<a:
        return None
    return b-a

_FOOTPRINTS = OrderedDict()
_FOOTPRINT_LOCK = threading.Lock()


def _footprint(handle, section):
    import eccodes as ec
    import numpy as np

    # Exact GRIB grid definition bytes identify the native geometry. Reuse
    # spherical corners across leads while still checking each record's field,
    # run, time, units and value mask independently.
    with _FOOTPRINT_LOCK:
        if section in _FOOTPRINTS:
            _FOOTPRINTS.move_to_end(section)
            return _FOOTPRINTS[section]
        lat = ec.codes_get_array(handle, 'latitudes')
        lon = (ec.codes_get_array(handle, 'longitudes') + 180) % 360 - 180
        indices = np.flatnonzero((lat >= 46.56) & (lat <= 47.99) & (lon >= -54.14) & (lon <= -52.03))
        cells = []
        for i in indices:
            if not 0 < i % 2540 < 2539 or not 0 < i // 2540 < 1289:
                raise ValueError('Crop touches the native grid edge')
            corners = []
            for dy, dx in [(-1, -1), (-1, 1), (1, 1), (1, -1)]:
                ids = [i, i + dx, i + dy * 2540, i + dy * 2540 + dx]
                la, lo = np.radians(lat[ids]), np.radians(lon[ids])
                x = float(np.mean(np.cos(la) * np.cos(lo)))
                y = float(np.mean(np.cos(la) * np.sin(lo)))
                z = float(np.mean(np.sin(la)))
                corners.append((math.degrees(math.atan2(y, x)), math.degrees(math.atan2(z, math.hypot(x, y)))))
            cells.append((int(i), float(lat[i]), float(lon[i]), tuple(corners)))
        sites = {name: int(ec.codes_grib_find_nearest(handle, la, lo)[0]['index'])
                 for name, la, lo in [('stjohns', 47.56, -52.71), ('whitbourne', 47.42, -53.55)]}
        _FOOTPRINTS[section] = (cells, sites)
        if len(_FOOTPRINTS) > 2:
            _FOOTPRINTS.popitem(last=False)
        return cells, sites


@lru_cache(maxsize=5)
def decode(payload, lead):
    import eccodes as ec
    if payload[:4] != b'GRIB' or payload[-4:] != b'7777' or int.from_bytes(payload[8:16], 'big') != len(payload):
        raise ValueError('Malformed GRIB')
    h = ec.codes_new_from_message(payload)
    try:
        names = 'edition discipline parameterCategory parameterNumber tablesVersion localTablesVersion centre typeOfLevel level stepType startStep endStep typeOfStatisticalProcessing gridType Ni Nj dataDate dataTime validityDate validityTime units'.split()
        meta = {k: ec.codes_get(h, k) for k in names}
        qualify(meta, lead)
        offset = ec.codes_get(h, 'offsetSection3')
        length = ec.codes_get(h, 'section3Length')
        if offset < 16 or length < 5 or offset + length > len(payload) - 4:
            raise ValueError('Malformed GRIB grid definition')
        geometry, sites = _footprint(h, payload[offset:offset + length])
        vals, missing = ec.codes_get_values(h), ec.codes_get(h, 'missingValue')
        cells = []
        for i, lat, lon, corners in geometry:
            v = float(vals[i])
            cells.append(dict(index=i, lat=lat, lon=lon, corners=[list(pos) for pos in corners],
                              value=v if math.isfinite(v) and v != missing and v >= 0 else None))
        return cells, sites.copy(), meta
    finally:
        ec.codes_release(h)

def grid_at(field,valid,*,reader=None):
    try:
        when=datetime.fromisoformat(valid.replace('Z','+00:00'))
        if when.tzinfo is None:raise ValueError('UTC required')
        hours=(when-RUN).total_seconds()/3600
        if field!='precipitation' or hours!=int(hours) or not 1<=hours<=48:raise ValueError('Unsupported precipitation time')
        lead=int(hours);cache=reader if reader is not None else Reader(CAMPAIGN_CACHE)
        records=[cache.get(key(dict(field='APCP',level='Sfc',lead=h))) for h in (lead-1,lead)]
        if any(r is None for r in records):raise ValueError('Missing or expired precipitation interval')
        import eccodes as ec
        try:
            a,b=[decode(r['payload'],h) for r,h in zip(records,(lead-1,lead))]
        except ec.CodesInternalError as exc:
            raise ValueError('Malformed precipitation GRIB') from exc
        if a[1]!=b[1] or len(a[0])!=len(b[0]):raise ValueError('Grid mismatch')
        cells=[]
        for x,y in zip(a[0],b[0]):
            if any(x[k]!=y[k] for k in ('index','lat','lon','corners')):raise ValueError('Grid mismatch')
            cells.append(dict(y,value=difference(x['value'],y['value'])))
        return dict(cells=cells,sites=b[1],units='mm',source='HRDPS',field=field,
                    valid=when.astimezone(timezone.utc).isoformat(),initialization=RUN.isoformat(),
                    intervalStart=(when-timedelta(hours=1)).isoformat(),intervalEnd=when.isoformat(),
                    receipt=max(r['receipt'] for r in records),parentReceipts=[r['receipt'] for r in records],
                    parentDigests=[r['digest'] for r in records], revision=records[-1]['key']['revision'],
                    expires=min(r['expires'] for r in records),statistic='deterministic',
                    unitsEvidence='ECCC APCP and GRIB2 0/1/8 = kg/m², numerically mm liquid-water equivalent',
                    decoderUnits=b[2]['units'])
    except (ValueError,KeyError,TypeError,OverflowError,CacheError,sqlite3.Error,OSError) as exc:return dict(why=str(exc))

def grid(field,hour):
    if type(hour)!=int or not 0<=hour<=3:return dict(why='Unsupported precipitation hour')
    return grid_at(field,(RUN+timedelta(hours=24+hour)).isoformat())
