from fastapi import APIRouter
from fastapi.responses import JSONResponse
from m4.lighting import sector as view
VERSION=1
router=APIRouter()
@router.get('/sector')
def sector(site:str,product:str,day:str,bearing:float=0):
 try:return view(site,product,day,bearing)
 except Exception:return JSONResponse({'error':'Lighting records unavailable or invalid'},status_code=422)
@router.get('/snow')
def snow(site:str,day:str):
 try:
  from m4.lighting.snow import view
  return view(site,day)
 except Exception:return JSONResponse({'error':'Snow unavailable or invalid'},status_code=422)
