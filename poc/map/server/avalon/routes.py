"""Main-app routes for retained forecasts and optional local basemaps."""
import hashlib,json,math,os,time,threading
from pathlib import Path
from fastapi import Request,HTTPException
from fastapi.responses import FileResponse,JSONResponse,Response
ROOT=Path(__file__).parent
LOCK=threading.Lock()
HEADERS={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Content-Security-Policy':"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}
def register(app):
    def guard(request):
        if request.url.hostname not in ('127.0.0.1','localhost','::1','testserver') or request.headers.get('sec-fetch-site')=='cross-site':raise HTTPException(403)
    @app.get('/avalon')
    def page(request:Request):
        guard(request)
        return FileResponse(ROOT/'index.html',headers=HEADERS)
    @app.get('/map_picker.js')
    @app.get('/profile_ui.js')
    @app.get('/profile_ui.css')
    def asset(request:Request):
        guard(request)
        return FileResponse(ROOT/request.url.path[1:],headers=HEADERS)
    @app.get('/overlay/{name}')
    def overlay(request:Request,name:str):
        guard(request)
        if name not in {f'{part}.{ext}' for part in ('shell','layers','timeline','focus') for ext in ('css','js')}:raise HTTPException(404)
        return FileResponse(ROOT/'overlay'/name,headers=HEADERS)
    @app.get('/map.json')
    @app.get('/satellite.json')
    @app.get('/satellite.png')
    def basemap(request:Request):
        guard(request)
        directory=os.environ.get('WEATHER_BASEMAP_DIR') or str(Path.home()/'.local/share/advancedWeather/basemaps')
        if not directory:raise HTTPException(404)
        try:
            folder=Path(directory);name=request.url.path[1:]
            manifest=json.loads((folder/'manifest.json').read_text());body=(folder/name).read_bytes()
            expiry=manifest['expires']
            if not isinstance(expiry,(int,float)) or not math.isfinite(expiry) or expiry<=time.time() or hashlib.sha256(body).hexdigest()!=manifest['files'][name]:raise ValueError()
        except (OSError,ValueError,KeyError,TypeError):raise HTTPException(404)
        return Response(body,media_type='image/png' if name.endswith('.png') else 'application/json',headers=HEADERS)
    @app.get('/point_selection.mjs')
    def point_selection(request:Request):
        guard(request)
        return FileResponse(ROOT/'point_selection.mjs',media_type='text/javascript',headers=HEADERS)
    @app.get('/geometry/{version}')
    def geometry(request:Request,version:str):
        guard(request)
        if request.query_params:raise HTTPException(404)
        from .geometry import geometry_at
        with LOCK:
            result=geometry_at(version)
        if result is None:raise HTTPException(404)
        return JSONResponse(result,headers=HEADERS)
    @app.get('/timeline')
    def timeline(request:Request):
        guard(request)
        from .timeline_index import build_index
        from .range_cache import ANCHOR
        from datetime import datetime,timezone
        now=datetime.now(timezone.utc).isoformat()
        try:
            from .range_cache import catalogue
            from .legacy import legacy_catalogue
            with LOCK:
                value=catalogue();value['records']=[{k:v for k,v in r.items() if k!='pointValues'} for r in value['records']];value['records'].extend(legacy_catalogue())
        except Exception:
            value=build_index([],anchor=ANCHOR,now=now,cutoff=now)
            value['why']='No readable retained forecasts. Open Explorer to use the illustrative scenes.'
        return JSONResponse(value,headers=HEADERS)
    @app.get('/frame')
    @app.get('/profile')
    def weather(request:Request,model:str='',field:str='',valid:str=''):
        guard(request)
        try:
            if model not in ('hr','wn') or field not in ('cloud','low','mid','high','wind','humidity','temperature','precipitation'):raise ValueError()
            from .legacy import grid_at as fallback
            with LOCK:
                if request.url.path=='/profile':
                    from .point_profile import profile
                    result=profile(model,field,fallback)
                else:
                    from .range_cache import grid_at
                    result=grid_at(model,field,valid)
                    if 'why' in result and not result.get('authoritative'):result=fallback(model,field,valid)
                    from .geometry import frame_grid_version
                    result=dict(result,gridVersion=frame_grid_version(model,field,result))
                return JSONResponse(result,headers=HEADERS)
        except Exception:return JSONResponse({'why':'Retained forecast unavailable'},headers=HEADERS)
