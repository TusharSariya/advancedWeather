from fastapi import APIRouter
from fastapi.responses import JSONResponse
from m4.satellite import evidence
VERSION=1
router=APIRouter()
@router.get('/evidence')
def read():
    try:
        return evidence()
    except (ValueError, OSError, ImportError):
        return JSONResponse({'error':'Retained satellite evidence unavailable or expired'}, status_code=422)
