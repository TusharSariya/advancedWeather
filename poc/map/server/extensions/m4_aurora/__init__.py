"""No acquisition endpoint; optional indexed local cache only."""
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from m4.aurora import evidence, Reader
from m4.cache import CAMPAIGN_CACHE, CacheError
VERSION=1
router=APIRouter()

@router.get('/evidence')
def read(target: str, setup: str, cutoff: str, method: str='visual'):
    try:
        cache = Reader(CAMPAIGN_CACHE) if CAMPAIGN_CACHE.is_file() else None
        return evidence(cache,target,setup,cutoff,method)
    except (ValueError,TypeError,CacheError):
        return JSONResponse({'error':'Unavailable: invalid selection or cache integrity'},status_code=422)
