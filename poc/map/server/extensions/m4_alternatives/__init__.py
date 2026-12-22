"""Documentation qualification, without remote reads or invented captures."""
from fastapi import APIRouter
VERSION = 1
router = APIRouter()

@router.get('/evidence')
def evidence():
    return {'version': 1, 'realOverlapVerified': False, 'dataRequests': 0,
            'products': [
                {'name': 'ECMWF IFS', 'status': 'capture-required', 'detail': 'Total cloud cover documented. No verified paired town capture.'},
                {'name': 'GEPS / REPS', 'status': 'qualification-required', 'detail': 'REPS removal planned early February 2028; GEPS successor resolution expected 15 km. Native cloud member capture unverified.'},
                {'name': 'ERA5', 'status': 'historical-only', 'detail': 'Reanalysis cannot be used as a forecast available at departure.'}]}

@router.get('/replay')
def replay():
    # Read the one reviewed cache identity, without constructing Cache (which writes).
    import sqlite3
    import json
    import time
    import hashlib
    from m4.cache import CAMPAIGN_CACHE, metadata_digest
    from m4.alternatives.decode import decode
    if not CAMPAIGN_CACHE.is_file():
        return {'status': 'missing', 'points': []}
    try:
        with sqlite3.connect(CAMPAIGN_CACHE.as_uri()+'?mode=ro', uri=True) as db:
            rows=db.execute('SELECT key,receipt,expires,rights,digest,payload,metadata FROM objects WHERE source=? LIMIT 100', ('ecmwf-ifs',)).fetchall()
        for key,receipt,expires,rights,digest,payload,metadata in rows:
            k=json.loads(key)
            if k.get('field') != 'tcc' or k.get('valid') != '2026-12-23T00:00:00+00:00' or k.get('member') != 'control':
                continue
            r=json.loads(rights)
            if r.get('store') is not True or r.get('free') is not True or r.get('revoked',False):
                return {'status':'rights-denied','points':[]}
            if expires <= time.time(): return {'status':'stale','points':[]}
            if hashlib.sha256(payload).hexdigest()!=digest or metadata != metadata_digest(key,receipt,expires,r,digest):
                return {'status':'integrity-failed','points':[]}
            return {'status':'retained-capture', 'valid':k['valid'], 'receipt':receipt,
                    'release':k.get('release'), 'member':'control', 'points':decode(payload),
                    'limitation':'Retained capture only. Historical departure availability and baseline difference unverified.'}
        return {'status':'missing','points':[]}
    except Exception:
        return {'status':'unavailable-or-malformed','points':[]}
