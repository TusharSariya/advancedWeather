"""Read-only projection of the two retained RDPS astronomy objects."""
import hashlib
import json
import sqlite3
import time
from pathlib import Path
from m4.cache import CAMPAIGN_CACHE, Key, metadata_digest, permission


def decode(regional=False):
    import eccodes as ec
    result = {'status': 'available', 'attribution': 'Environment and Climate Change Canada; modified local extraction', 'rows': []}
    with sqlite3.connect(f'file:{CAMPAIGN_CACHE}?mode=ro', uri=True) as db:
        for field, number in [('SeeingIndex',39),('SkyTransparencyIndex',38)]:
            key = Key('rdps-astro-raw','2026-12-22T00:00:00Z','2026-12-23T01:00:00Z','2026-12-22','deterministic',field,'EAtm','RLatLon0.09','continental')
            row = db.execute('SELECT receipt,expires,rights,digest,payload,metadata FROM objects WHERE key=?',(key.identity(),)).fetchone()
            if row is None: raise ValueError('missing')
            receipt,expires,rights,digest,payload,metadata=row
            rights=json.loads(rights);permission(rights)
            if db.execute('SELECT 1 FROM revoked WHERE source=?',(key.source,)).fetchone(): raise ValueError('revoked')
            if expires<=time.time(): raise ValueError('expired')
            if metadata!=metadata_digest(key.identity(),receipt,expires,rights,digest) or hashlib.sha256(payload).hexdigest()!=digest: raise ValueError('integrity')
            h=ec.codes_new_from_message(payload)
            try:
                actual=[ec.codes_get(h,k) for k in ['discipline','parameterCategory','parameterNumber','dataDate','dataTime','validityDate','validityTime']]
                if actual!=[0,19,number,20261222,0,20261223,100]: raise ValueError('metadata')
                if ec.codes_get(h,'typeOfLevel') not in ('atmosphere','entireAtmosphere','atmosphereSingleLayer'):raise ValueError('level')
                points=[]
                for name,lat,lon in [('St. John’s',47.56,-52.71),('Whitbourne',47.42,-53.55)]:
                    nearest=ec.codes_grib_find_nearest(h,lat,lon)[0]
                    # Separate indexed array decode must reproduce nearest-point lookup.
                    indexed=float(ec.codes_get_values(h)[nearest['index']])
                    if indexed!=nearest['value'] or indexed not in range(6):raise ValueError('decode mismatch')
                    points.append({'site':name,'value':indexed,'index':nearest['index'], 'latitude':nearest['lat'], 'longitude':(nearest['lon']+180)%360-180})
                cells=[]
                if regional:
                    native={}
                    values=ec.codes_get_values(h)
                    for lat in (46.8,47.0,47.2,47.4,47.6,47.8,48.0):
                        for lon in (-54.2,-54.0,-53.8,-53.6,-53.4,-53.2,-53.0,-52.8,-52.6):
                            point=ec.codes_grib_find_nearest(h,lat,lon)[0]
                            i=int(point['index']);v=float(values[i])
                            if v!=point['value']:raise ValueError('regional decode mismatch')
                            native[i]=dict(index=i,latitude=float(point['lat']),longitude=float((point['lon']+180)%360-180),value=v if v in range(6) else None)
                    cells=list(native.values())
                    if not cells or len(cells)>1000:raise ValueError('regional coverage')
                result['rows'].append({'field':field,'parameter':f'0/19/{number}','level':'EAtm','units':'raw categorical code; physical units unqualified','initialization':key.initialization,'release':None,'receipt':receipt,'valid':key.valid,'expires':expires,'sha256':digest,'points':points,'cells':cells})
            finally:ec.codes_release(h)
    return result


DERIVED_KEY = Key('rdps-astro-derived','2026-12-22T00:00:00Z','2026-12-23T01:00:00Z','2026-12-22','deterministic','indices','EAtm','RLatLon0.09','continental')


REGIONAL_KEY = __import__("dataclasses").replace(DERIVED_KEY,revision="regional-v1")

def project():
    # Operator-only command. Never called by the HTTP router.
    from m4.cache import campaign_cache
    data = decode(regional=True)
    with sqlite3.connect(f'file:{CAMPAIGN_CACHE}?mode=ro', uri=True) as db:
        raw = db.execute("SELECT rights,expires FROM objects WHERE source='rdps-astro-raw'").fetchall()
    rights = json.loads(raw[0][0])
    for item, _ in raw:
        permission(json.loads(item))
    cache = campaign_cache()
    cache.acquire(REGIONAL_KEY, rights=rights, expires=min(x[1] for x in raw), fetch=lambda:json.dumps(data,allow_nan=False).encode())


def view():
    # Read-through is forbidden: missing projection never invokes decoding/acquisition.
    with sqlite3.connect(f'file:{CAMPAIGN_CACHE}?mode=ro', uri=True) as db:
        selected=REGIONAL_KEY if db.execute('SELECT 1 FROM objects WHERE key=?',(REGIONAL_KEY.identity(),)).fetchone() else DERIVED_KEY
        row=db.execute('SELECT receipt,expires,rights,digest,payload,metadata FROM objects WHERE key=?',(selected.identity(),)).fetchone()
        if row is None:raise ValueError('missing projection')
        receipt,expires,rights,digest,payload,metadata=row
        rights=json.loads(rights);permission(rights)
        if expires<=time.time():raise ValueError('expired')
        if metadata!=metadata_digest(selected.identity(),receipt,expires,rights,digest) or hashlib.sha256(payload).hexdigest()!=digest:raise ValueError('integrity')
        data=json.loads(payload)
        if len(data['rows'])!=2:raise ValueError('shape')
        for record in data['rows']:
            key=Key('rdps-astro-raw',record['initialization'],record['valid'],'2026-12-22','deterministic',record['field'],'EAtm','RLatLon0.09','continental')
            raw=db.execute('SELECT receipt,expires,rights,digest,payload,metadata FROM objects WHERE key=?',(key.identity(),)).fetchone()
            if raw is None:raise ValueError('missing original')
            rr,re,rights,rd,rp,rm=raw
            rights=json.loads(rights);permission(rights)
            if re<=time.time() or rr!=record['receipt'] or rd!=record['sha256']:raise ValueError('original mismatch')
            if rm!=metadata_digest(key.identity(),rr,re,rights,rd) or hashlib.sha256(rp).hexdigest()!=rd:raise ValueError('original integrity')
            if db.execute('SELECT 1 FROM revoked WHERE source IN (?,?)',(key.source,DERIVED_KEY.source)).fetchone():raise ValueError('revoked')
        return data
