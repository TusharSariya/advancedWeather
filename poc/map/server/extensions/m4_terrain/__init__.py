from fastapi import APIRouter
from fastapi.responses import JSONResponse
from m4.terrain.worldcover import view
VERSION=1
router=APIRouter()
@router.get('/worldcover')
def worldcover(site:str,bearing:float=0):
    try:return view(site,bearing)
    except Exception:return JSONResponse({'error':'WorldCover unavailable or invalid'},status_code=422)
