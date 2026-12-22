"""Read-only evidence gaps. Never converts retained archive counts into weather."""
from fastapi import APIRouter
import sqlite3
from m4.cache import CacheError
VERSION = 1
router = APIRouter()
SOURCES = [
    {'id':'aviation','status':'blocked','reason':'No retained native report with complete receipt; TGFTP third-party rights unconfirmed.'},
    {'id':'eccc-hourly','status':'validation-only','reason':'November 2026 archive: CYYT 719, CYQX 718 usable visibility hours; complete receipt unknown.'},
    {'id':'ghcnh','status':'blocked','reason':'No permitted native observation retained.'},
    {'id':'igra','status':'blocked','reason':'No permitted sounding retained; upper-air cannot substitute surface visibility.'},
    {'id':'buoys','status':'blocked','reason':'No discovered SWOB object or verified native QC; seasonal absence is unknown, not calm.'},
]

@router.get('/evidence')
def evidence():
    return {'version':1,'sources':SOURCES,'stations':[],
            'anchors':[{'id':'st-johns','latitude':47.56,'longitude':-52.71},
                       {'id':'whitbourne','latitude':47.42,'longitude':-53.55}],
            'baseline':'Retained archive counts unchanged: 1437 usable hours. No station proxy establishes a site outcome.',
            'acquisition':'disabled','initializationUtc':None,'releaseUtc':None,'fullReceiptUtc':None}

# Deliberately bypass Cache.__init__/transaction: browser reads must never write DB.
def retained(cutoff, offset=0):
    import sqlite3
    import time
    from m4.cache import Cache, Key, CAMPAIGN_CACHE
    from m4.observations import climate_archive
    key=Key('eccc-hourly-archive','2026-01-01T00:00:00Z','2026-01-01T00:00:00Z','2026-12-22','station','hourly-archive','surface','station','8403505')
    cache=object.__new__(Cache)
    with sqlite3.connect(CAMPAIGN_CACHE.as_uri()+'?mode=ro',uri=True) as db:
        row=cache._get(db,key,time.time())
    if row is None: return None
    if row['rights'].get('role')!='historical_archive_only': raise ValueError('archive rights missing')
    result=climate_archive(row['payload'],row['receipt'],cutoff,offset)
    result['digest']=row['digest']
    return result

@router.get('/archive')
def archive(cutoffUtc: str='2026-12-23T01:00:00Z', offset: int=0):
    try:
        station=retained(cutoffUtc,offset)
        return {'version':1,'stations':[station] if station else [],'sources':SOURCES,
                'attribution':'Data Source: Environment and Climate Change Canada'}
    except (ValueError,KeyError,UnicodeError,OSError,sqlite3.Error,CacheError):
        return {'version':1,'stations':[],'sources':SOURCES,'error':'Local archive missing or invalid'}
