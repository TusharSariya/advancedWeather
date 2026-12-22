"""Loopback-only evidence inspection. Never acquires or initializes storage."""
from pathlib import Path
from urllib.parse import urlsplit
import ipaddress
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
try:
    from ..m3_packages import Reader, package, metadata, slice_read, response
    from ...m4.inventory import build_registry
except ImportError:
    from extensions.m3_packages import Reader, package, metadata, slice_read, response
    from m4.inventory import build_registry

VERSION = 1
router = APIRouter()
ROOT = Path(__file__).resolve().parents[5]

def guard(request, action):
    try:
        host = request.url.hostname
        if not request.client or not ipaddress.ip_address(request.client.host).is_loopback or host not in ('localhost', '127.0.0.1', '::1'):
            raise PermissionError()
        origin = request.headers.get('origin')
        if origin and origin != str(request.base_url).rstrip('/'):
            raise PermissionError()
        return action()
    except PermissionError:
        return JSONResponse({'error': 'LOCAL_ONLY'}, status_code=403)
    except Exception:
        return JSONResponse({'error': 'UNAVAILABLE'}, status_code=404)

@router.get('/layers')
def layers(request: Request):
    def read():
        registry = build_registry(ROOT)
        sources = [{k: s[k] for k in ('product_id','source','disposition','supported_fields','timing','rights','retention','quality','gaps','evidence')} for s in registry['sources']]
        packages = []
        try:
            store = Reader()
            for item in store.catalogue():
                try:
                    p = package(store, item['id'])
                    packages.append({'provenance': metadata(p), 'nativeTimes': [f['validUtc'] for f in p['manifest']['frames']]})
                except Exception:
                    continue
        except Exception:
            pass
        return {'version': 1, 'sources': sources, 'packages': packages, 'refresh': 'manual inspection only'}
    return guard(request, read)

@router.get('/coverage')
def coverage(request: Request, packageId: str):
    def read():
        p = package(Reader(), packageId)
        return {'provenance': metadata(p), 'nativeTimes': [f['validUtc'] for f in p['manifest']['frames']]}
    return guard(request, read)

def selected(packageId, run, revision, validUtc, cutoffUtc, generation):
    data = slice_read(packageId, run, validUtc, cutoffUtc, generation)
    if data['provenance']['revision'] != revision:
        raise ValueError()
    data['selection'] = dict(packageId=packageId, run=run, revision=revision, validUtc=validUtc, cutoffUtc=cutoffUtc, generation=generation)
    return response(data, data['cells'])

@router.get('/area')
def area(request: Request, packageId: str, run: str, revision: str, validUtc: str, cutoffUtc: str, generation: int):
    return guard(request, lambda: selected(packageId, run, revision, validUtc, cutoffUtc, generation))

def town(data, site):
    if site not in ('stjohns', 'whitbourne'):
        raise ValueError()
    index = data['sites'].get(site)
    return response(data, [c for c in data['cells'] if c['index'] == index])

@router.get('/point')
def point(request: Request, packageId: str, run: str, revision: str, validUtc: str, cutoffUtc: str, generation: int, site: str):
    return guard(request, lambda: town(selected(packageId, run, revision, validUtc, cutoffUtc, generation), site))

@router.get('/series')
def series(request: Request, packageId: str, run: str, revision: str, cutoffUtc: str, generation: int, site: str):
    def read():
        p = package(Reader(), packageId)
        return {'frames': [town(selected(packageId, run, revision, f['validUtc'], cutoffUtc, generation), site) for f in p['manifest']['frames']]}
    return guard(request, read)

@router.get('/budget')
def budget(request: Request):
    return guard(request, lambda: {'status': 'acquisition_disabled', 'providerRequests': 0, 'providerBytes': 0, 'spend': 0, 'campaignBalance': None, 'note': 'No campaign ledger opened; balance unknown'})

@router.get('/preflight')
def preflight(request: Request, packageId: str):
    def read():
        p = package(Reader(), packageId)
        return {'packageId': p['id'], 'missingSubset': [], 'cachedFrames': len(p['manifest']['frames']), 'admitted': False, 'reason': 'Acquisition disabled; operator authorization and reviewed bounds required', 'providerRequests': 0}
    return guard(request, read)

@router.get('/cache/area')
def cache_area(request: Request, source: str, initialization: str, valid: str, revision: str, member: str, field: str, level: str, geometry: str, region: str, cutoffUtc: str, release: str | None = None):
    def action():
        try:
            from ...m4.api import read
            from ...m4.cache import Key
        except ImportError:
            from m4.api import read
            from m4.cache import Key
        return read(Key(source, initialization, valid, revision, member, field, level, geometry, region, release), cutoffUtc)
    return guard(request, action)
