"""Main-app routes for retained forecasts and optional local basemaps."""
import hashlib,json,math,os,sqlite3,time,threading
from dataclasses import asdict, replace
from datetime import timedelta
from starlette.concurrency import run_in_threadpool
from pathlib import Path
from fastapi import Request,HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse,JSONResponse,Response
ROOT=Path(__file__).parent
LOCK=threading.Lock()
HEADERS={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Content-Security-Policy':"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}
DIRECTION_FIXTURE = (ROOT.parents[3]
                     / 'docs/experiments/directional-visibility/synthetic-replay.json')
DIRECTION_SCENARIOS = ('bank', 'masked-bank', 'late-receipt', 'retained')
DIRECTION_METHODS = ('visual', 'camera', 'telescope')


def _evidence_id(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def _method_replay(snapshot, scenario, site, target, rows):
    for row in rows:
        for method in row['methods']:
            method['key'] = dict(snapshot=snapshot, scenario=scenario, site=site, target=target,
                                 instrument=method['method'], start_utc=row['valid_utc'],
                                 end_utc=method.pop('end_utc', row['valid_utc']))
    return dict(version='avalon-directional-replay/v1', snapshot=snapshot, scenario=scenario,
                site=site, target=target, rows=rows)


def _synthetic_direction_replay(scenario):
    from .event_geometry import PUBLIC_SITES, stamp, utc
    from .geometry import AIRLESS, horizon_trace
    from .observing_methods import (Background, Bounds, ExposureSegment, RADIANCE_UNIT, Sample,
                                    evaluate_camera, evaluate_telescope, evaluate_visual)
    from .path_extinction import PathIdentity, integrate_path
    from .ray_geometry import Cell, Layer, trace_ray

    fixture = json.loads(DIRECTION_FIXTURE.read_text())
    site = PUBLIC_SITES[fixture['site']]
    target = fixture['target']
    cells = tuple(Cell(c['cell_id'], tuple(tuple(x) for x in c['corners_deg']),
                       tuple(Layer(*layer) for layer in c['layers'])) for c in fixture['cells'])
    coefficient = fixture['bank_extinction_per_km']
    timing = {key: fixture[key] for key in
              ('release_utc', 'receipt_utc', 'complete_receipt_utc', 'cutoff_utc')}
    if scenario == 'late-receipt':
        timing['complete_receipt_utc'] = fixture['late_receipt_utc']
    rows = []
    optics = fixture['optics']
    band = optics['band']
    sky = Bounds(optics['background_radiance'], optics['background_radiance'])
    target_radiance = Bounds(optics['target_excess_radiance'], optics['target_excess_radiance'])
    target_rate = Bounds(optics['target_electrons_per_second'], optics['target_electrons_per_second'])
    for point in fixture['positions']:
        valid = point['valid_utc']
        start = utc(valid)
        effective_cutoff = min(start, utc(timing['cutoff_utc']))
        qualified = all(utc(timing[key]) <= effective_cutoff
                        for key in ('release_utc', 'receipt_utc', 'complete_receipt_utc'))
        position = dict(point, site=site.id, convention=AIRLESS, source='Synthetic Jupiter direction')
        terrain = horizon_trace(site, target, valid, position, {
            'site': asdict(site), 'valid_utc': valid, 'bearing_deg': point['azimuth_deg'],
            'convention': AIRLESS, 'bounds_deg': fixture['horizon_bounds_deg'],
            'gaps': [], 'source': 'Synthetic terrain',
        })
        identity = PathIdentity(site.id, start, scenario)

        def sightline(altitude):
            segments = trace_ray(lat_deg=site.latitude_deg, lon_deg=site.longitude_deg,
                                 observer_height_m=site.height_m, azimuth_deg=point['azimuth_deg'],
                                 elevation_deg=altitude, ceiling_m=fixture['ceiling_m'],
                                 radius_m=fixture['radius_m'], cells=cells)
            if not qualified:
                segments = tuple(replace(segment, cloud_layers=(), unknown_layers=(), grid_gap='after_cutoff')
                                 for segment in segments)
            elif scenario == 'masked-bank':
                segments = tuple(replace(segment, cloud_layers=(), unknown_layers=(), grid_gap='masked_cell')
                                 if segment.cell_id == 'bank' else segment for segment in segments)
            return integrate_path(identity, segments, {('bank', 'low'): coefficient})

        path = sightline(point['altitude_deg'])
        zenith = sightline(90)
        sample = Sample(path, terrain['status'] == 'clear', band,
                        (Background('sky', 'sky', band, RADIANCE_UNIT, sky),),
                        target_excess_radiance=target_radiance,
                        unattenuated_target_electrons_per_second=target_rate)
        mid = start + timedelta(seconds=optics['support_seconds'])
        end = start + timedelta(seconds=optics['exposure_seconds'])
        exposure = (ExposureSegment(start, mid, sample), ExposureSegment(mid, end, None))
        traces = (
            evaluate_visual(sample, min_contrast=optics['min_contrast']),
            evaluate_camera(identity, end, exposure, band=band,
                            max_support_seconds=optics['support_seconds'],
                            detector_response=optics['detector_response'],
                            min_signal_electrons=optics['min_signal_electrons'],
                            max_charge_electrons=optics['max_charge_electrons']),
            evaluate_telescope(sample, min_contrast=optics['min_contrast'],
                               max_blur_arcsec=optics['max_blur_arcsec']),
        )
        methods = [asdict(trace) for trace in traces]
        methods[1]['end_utc'] = stamp(end)
        rows.append(dict(valid_utc=valid, horizon=terrain, path=asdict(path), zenith=asdict(zenith),
                         methods=methods, cloud_context=None,
                         weather=dict(timing, model=fixture['model'], valid_utc=valid,
                                      effective_cutoff_utc=stamp(effective_cutoff),
                                      eligibility='available' if qualified else 'after_cutoff'),
                         loss_accounting='Direct cloud transmission already applied in method checks'))
    result = _method_replay(_evidence_id(fixture), scenario, site.id, target, rows)
    units = dict(slant_distance='m', altitude='deg', optical_depth='1', transmission='1',
                 extinction='km^-1')
    return dict(result, evidence_kind='simulation', units=units, declared_optics=optics,
                synthetic_grid=dict(radius_m=fixture['radius_m'], ceiling_m=fixture['ceiling_m'],
                                    cells=fixture['cells'], extinction_per_km={'bank/low': coefficient}))


def _retained_direction_replay():
    from .cell_profile import directional_profile
    from .event_geometry import EventSpec, PUBLIC_SITES, stamp, utc

    site, target = PUBLIC_SITES['whitbourne'], 'jupiter'
    valid, cutoff = '2026-12-23T06:00:00Z', '2026-12-23T01:00:00Z'
    context = directional_profile(EventSpec(target, site, cutoff, valid, valid), valid, 'reference')
    cloud = context['cloud']
    evidence = cloud['evidence'] or {}
    receipts = [evidence[key] for key in ('receipt', 'recordReceipt') if evidence.get(key)]
    complete_receipt = stamp(max(map(utc, receipts))) if evidence.get('recordReceipt') else None
    weather = dict(valid_utc=valid, model=cloud['model'], release_utc=evidence.get('release'),
                   receipt_utc=evidence.get('receipt'), complete_receipt_utc=complete_receipt,
                   cutoff_utc=cutoff, effective_cutoff_utc=context['effective_weather_cutoff_utc'],
                   eligibility=cloud['status'])
    gap = 'retained_directional_inputs_unavailable'
    row = dict(valid_utc=valid, horizon=context['horizon'], path=None, zenith=None,
               cloud_context=cloud, weather=weather, loss_accounting=None,
               support_gaps=['qualified_replay_position', 'qualified_terrain', 'cloud_layer_bounds',
                             'extinction', 'band_matched_background', 'exposure_continuity', 'seeing'],
               methods=[dict(method=method, status='unknown', limiting_reason=gap, checks=[])
                        for method in DIRECTION_METHODS])
    snapshot = _evidence_id(dict(position=context['horizon']['position'], cloud=cloud))
    result = _method_replay(snapshot, 'retained', site.id, target, [row])
    return dict(result, evidence_kind='retained-context',
                units=dict(surface_distance='m', total_cloud='%'))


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

    @app.get('/avalon/directional-replay')
    def directional_replay(request: Request, scenario: str):
        guard(request)
        if (request.query_params.multi_items() != [('scenario', scenario)]
                or scenario not in DIRECTION_SCENARIOS):
            raise HTTPException(400, 'Invalid directional replay request')
        result = (_retained_direction_replay() if scenario == 'retained'
                  else _synthetic_direction_replay(scenario))
        return JSONResponse(jsonable_encoder(result), headers=HEADERS)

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
