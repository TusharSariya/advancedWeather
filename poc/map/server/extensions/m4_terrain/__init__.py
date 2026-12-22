from fastapi import APIRouter
from fastapi.responses import JSONResponse
from m4.terrain.worldcover import view
VERSION=1
router=APIRouter()
@router.get('/worldcover')
def worldcover(site:str,bearing:float=0):
    try:return view(site,bearing)
    except Exception:return JSONResponse({'error':'WorldCover unavailable or invalid'},status_code=422)

from m4.terrain.mrdem import view as mrdem_view
from m4.terrain.buildings import view as buildings_view

@router.get('/mrdem')
def mrdem(site:str,bearing:float=0):
    try:return mrdem_view(site,bearing)
    except Exception:return JSONResponse({'error':'MRDEM unavailable or invalid'},status_code=422)

@router.get('/buildings')
def buildings(site:str,bearing:float=0):
    try:return buildings_view(site,bearing)
    except Exception:return JSONResponse({'error':'Overture buildings unavailable or invalid'},status_code=422)

@router.get('/hrdem')
def hrdem(site:str,bearing:float=0):
    try:return mrdem_view(site,bearing,'hrdem')
    except Exception:return JSONResponse({'error':'HRDEM unavailable or invalid'},status_code=422)
