"""Main-app routes for retained forecasts and optional local basemaps."""
import hashlib,json,math,os,sqlite3,time,threading
from starlette.concurrency import run_in_threadpool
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
    @app.get('/device_location.js')
    @app.get('/device_location.css')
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
    @app.get('/sky_view.mjs')
    def sky_view(request: Request):
        guard(request)
        return FileResponse(ROOT/'sky_view.mjs', media_type='text/javascript', headers=HEADERS)
    @app.get('/avalon/sky')
    def sky_track(request: Request, site: str, target: str, selected: str, cutoff: str,
                  start: str, end: str, mode: str, setup: str | None = None):
        guard(request)
        from .event_geometry import EventSpec, PUBLIC_SITES, sky_track as track, stamp, utc
        parameters = request.query_params.multi_items()
        if (len(parameters) != len(dict(parameters))
                or set(dict(parameters)) - {'site', 'target', 'selected', 'cutoff', 'start', 'end', 'mode', 'setup'}
                or any(len(value) > 48 for _, value in parameters)):
            raise HTTPException(400, 'Invalid sky request')
        try:
            spec = EventSpec(target, PUBLIC_SITES[site], stamp(utc(cutoff)), stamp(utc(start)),
                             stamp(utc(end)), stamp(utc(setup)) if setup is not None else None)
            result = track(spec, selected, mode)
        except (KeyError, ValueError, OverflowError):
            raise HTTPException(400, 'Invalid sky request')
        return JSONResponse(result, headers=HEADERS)
    @app.get('/direction_panel.mjs')
    def direction_panel(request: Request):
        guard(request)
        return FileResponse(ROOT/'direction_panel.mjs', media_type='text/javascript', headers=HEADERS)

    @app.get('/avalon/direction')
    def direction(request: Request, site: str, target: str, selected: str, cutoff: str,
                  mode: str, setup: str | None = None):
        guard(request)
        from .cell_profile import directional_profile
        from .event_geometry import EventSpec, PUBLIC_SITES, stamp, utc

        parameters = request.query_params.multi_items()
        if (len(parameters) != len(dict(parameters))
                or set(dict(parameters)) - {'site', 'target', 'selected', 'cutoff', 'mode', 'setup'}
                or any(len(value) > 48 for _, value in parameters)):
            raise HTTPException(400, 'Invalid direction request')
        try:
            valid = stamp(utc(selected))
            spec = EventSpec(target, PUBLIC_SITES[site], stamp(utc(cutoff)), valid, valid,
                             stamp(utc(setup)) if setup else None)
            result = directional_profile(spec, valid, mode)
        except (KeyError, ValueError, OverflowError):
            raise HTTPException(400, 'Invalid direction request')
        return JSONResponse(result, headers=HEADERS)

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
    def private_replay(request):
        guard(request)
        if request.client is None or request.client.host not in ('127.0.0.1', '::1', 'testclient'):
            raise HTTPException(403)
        origin = str(request.base_url).rstrip('/')
        if request.headers.get('origin', origin) != origin:
            raise HTTPException(403)
        if request.query_params:
            raise HTTPException(400, 'Unexpected member replay parameters')

    @app.get('/avalon/members/coverage')
    def member_coverage(request: Request):
        private_replay(request)
        from .range_cache import member_coverage as coverage
        return JSONResponse(coverage(), headers=HEADERS)

    @app.post('/avalon/members/profile')
    async def member_profile(request: Request):
        private_replay(request)
        if (request.headers.get('content-encoding')
                or request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json'):
            raise HTTPException(400, 'Invalid member replay request')
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 512:
                raise HTTPException(413, 'Member replay body too large')
            body.extend(chunk)
        from .cell_profile import InvalidCell, member_profile as profile
        try:
            data = json.loads(body)
            value = await run_in_threadpool(profile, data)
        except (InvalidCell, json.JSONDecodeError, UnicodeDecodeError, RecursionError):
            raise HTTPException(400, 'Invalid member replay request')
        except (OSError, ValueError, RuntimeError, sqlite3.Error):
            return JSONResponse({'status': 'unavailable', 'why': 'Pinned member replay unavailable'},
                                status_code=503, headers=HEADERS)
        return JSONResponse(value, headers=HEADERS)

    @app.post('/profile')
    async def selected_profile(request: Request):
        guard(request)
        # Require loopback transport and same-origin browser requests. Requests
        # from local scripts may omit the Origin header.
        if request.client is None or request.client.host not in ('127.0.0.1', '::1', 'testclient'):
            raise HTTPException(403)
        if request.headers.get('origin', str(request.base_url).rstrip('/')) != str(request.base_url).rstrip('/'):
            raise HTTPException(403)
        if (request.query_params or request.headers.get('content-encoding')
                or request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json'):
            raise HTTPException(400, 'Invalid profile request')
        length = request.headers.get('content-length')
        if length is not None and (not length.isascii() or not length.isdecimal() or len(length) > 3 or int(length) > 256):
            raise HTTPException(413, 'Profile body too large')
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 256:
                raise HTTPException(413, 'Profile body too large')
            body.extend(chunk)
        try:
            data = json.loads(body)
            if type(data) is not dict or data.keys() != {'model', 'field', 'gridVersion', 'cellId'}:
                raise ValueError()
        except (ValueError, RecursionError):
            raise HTTPException(400, 'Invalid profile request')
        from .cell_profile import InvalidCell, SnapshotChanged, cell_profile
        try:
            value = await run_in_threadpool(cell_profile, data['model'], data['field'],
                                            data['gridVersion'], data['cellId'])
        except InvalidCell:
            raise HTTPException(400, 'Invalid grid selection')
        except (SnapshotChanged, OSError, RuntimeError, sqlite3.Error):
            return JSONResponse({'status': 'unavailable', 'why': 'Retained profile unavailable'},
                                status_code=503, headers=HEADERS)
        return JSONResponse(value, headers=HEADERS)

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
