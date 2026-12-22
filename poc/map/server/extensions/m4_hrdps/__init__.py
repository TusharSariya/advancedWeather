from fastapi import APIRouter
from fastapi.responses import JSONResponse
from m4.hrdps.regional import region
from m4.cache import CacheError
VERSION=1
router=APIRouter()
@router.get('/region')
def read(field:str,valid:str,cutoff:str):
    try: return region(field,valid,cutoff)
    except (ValueError,TypeError,OSError,ImportError,RuntimeError,CacheError):
        return JSONResponse({'error':'Regional data unavailable or decoder missing'},status_code=422)
