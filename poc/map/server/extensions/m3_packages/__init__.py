"""Read-only, loopback local-package projection; no acquisition or fallback."""
from contextlib import contextmanager
from datetime import datetime, timedelta
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import sqlite3

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
try:
    from ...m3.packages import PackageStore
except ImportError:  # app.py launched directly
    from m3.packages import PackageStore

SAFE_MISSING_REASONS = frozenset({"masked_cell", "missing_value", "outside_coverage"})

VERSION = 1
router = APIRouter()


class Reader(PackageStore):
    def __init__(self):
        self.root = Path(os.environ.get('M3_STORE', Path.home() / '.advancedWeather' / 'm3')).resolve()
        self.blobs = self.root / 'blobs'

    @contextmanager
    def _db(self):
        db = sqlite3.connect((self.root / 'catalogue.sqlite3').as_uri() + '?mode=ro', uri=True)
        try:
            yield db
        finally:
            db.close()


def utc(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z', value):
        raise ValueError()
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def package(store, package_id):
    if not re.fullmatch('[0-9a-f]{64}', package_id):
        raise ValueError()
    p = store.get(package_id)
    m, identity = p['manifest'], p['identity']
    if type(m['schemaVersion']) is not int or m['schemaVersion'] != 1 or type(m['synthetic']) is not bool or m['units'] != '%':
        raise ValueError()
    for key in ('provider', 'field', 'level', 'member', 'grid', 'revision'):
        if not re.fullmatch(r'[A-Za-z0-9_. -]{1,120}', identity[key]):
            raise ValueError()
    run = utc(identity['run'])
    chronology = [run] + [utc(m[k]) for k in ('issueUtc', 'releaseUtc') if m[k] is not None] + [utc(m['fullReceiptUtc'])]
    if chronology != sorted(chronology) or m['source'] != identity['provider']:
        raise ValueError()
    for key in ('run', 'revision'):
        if key in m and m[key] != identity[key]:
            raise ValueError()
    frames = m['frames']
    leads = identity['leads']
    if not leads or any(not number(v) or v < 0 for v in leads) or len(set(leads)) != len(leads):
        raise ValueError()
    expected = {run + timedelta(hours=lead) for lead in leads}
    if (not frames or len(frames) != len(expected)
            or {utc(f['validUtc']) for f in frames} != expected
            or len({f['file'] for f in frames}) != len(frames)):
        raise ValueError()
    for f in frames:
        if f['file'] not in p['files'] or not re.fullmatch('[0-9a-f]{64}', f['sha256']):
            raise ValueError()
        for key in ('run', 'revision'):
            if key in f and f[key] != identity[key]:
                raise ValueError()
    return p


def metadata(p):
    m, i = p['manifest'], p['identity']
    return {'packageId': p['id'], 'schemaVersion': 1, 'source': i['provider'],
            'run': i['run'], 'field': i['field'], 'level': i['level'],
            'member': i['member'], 'grid': i['grid'], 'revision': i['revision'],
            'units': '%', 'synthetic': m['synthetic'], 'issueUtc': m['issueUtc'],
            'releaseUtc': m['releaseUtc'], 'fullReceiptUtc': m['fullReceiptUtc']}


def guard(request, action):
    try:
        if not request.client or not ipaddress.ip_address(request.client.host).is_loopback:
            return JSONResponse({'error': {'code': 'LOOPBACK_ONLY'}}, status_code=403)
        return action()
    except Exception:
        return JSONResponse({'error': {'code': 'PACKAGE_UNAVAILABLE'}}, status_code=404)


@router.get('/catalogue')
def catalogue(request: Request):
    def read():
        store = Reader()
        items = []
        for candidate in store.catalogue():
            try:
                p = package(store, candidate['id'])
                items.append({'provenance': metadata(p), 'coverage': {'nativeTimes': [f['validUtc'] for f in p['manifest']['frames']]}})
            except Exception:
                continue
        return {'packages': items}
    return guard(request, read)


@router.get('/{package_id}/times')
def times(request: Request, package_id: str):
    def read():
        p = package(Reader(), package_id)
        return {'provenance': metadata(p), 'coverage': {'nativeTimes': [f['validUtc'] for f in p['manifest']['frames']]}}
    return guard(request, read)


def slice_read(package_id, run, validUtc, cutoffUtc, generation):
    p = package(Reader(), package_id)
    m = p['manifest']
    if run != p['identity']['run'] or generation < 0 or utc(m['fullReceiptUtc']) > utc(cutoffUtc) or (m['issueUtc'] is not None and utc(m['issueUtc']) > utc(cutoffUtc)) or (m['releaseUtc'] is not None and utc(m['releaseUtc']) > utc(cutoffUtc)):
        raise ValueError()
    frame = next(f for f in m['frames'] if f['validUtc'] == validUtc)
    cells = json.loads(p['files'][frame['file']])
    result = []
    for c in cells:
        if type(c['index']) is not int or c['index'] < 0 or not number(c['lat']) or not -90 <= c['lat'] <= 90 or not number(c['lon']) or not -180 <= c['lon'] <= 180:
            raise ValueError()
        if c['value'] is not None and (not number(c['value']) or not 0 <= c['value'] <= 100):
            raise ValueError()
        if len(c['corners']) != 4 or any(len(v) != 2 or not all(number(n) for n in v) or not -180 <= v[0] <= 180 or not -90 <= v[1] <= 90 for v in c['corners']):
            raise ValueError()
        cell = {k: c[k] for k in ('index', 'lat', 'lon', 'corners', 'value')}
        reason = c.get('missingReason')
        cell['missingReason'] = None if c['value'] is not None else (
            reason if isinstance(reason, str) and reason in SAFE_MISSING_REASONS else 'masked_cell')
        result.append(cell)
    if len({c['index'] for c in result}) != len(result):
        raise ValueError()
    return {'provenance': {**metadata(p), 'originalSha256': frame['sha256'], 'validUtc': validUtc, 'cutoffUtc': cutoffUtc}, 'generation': generation, 'sites': {k: v for k, v in frame.get('sites', {}).items() if k in ('stjohns', 'whitbourne') and type(v) is int}, 'cells': result}


def response(data, cells):
    data['cells'] = cells
    data['coverage'] = {'status': 'available' if cells else 'outside', 'cellCount': len(cells), 'missingCount': sum(c['value'] is None for c in cells)}
    return data


def contains(c, lon, lat):
    # Convex native quadrilateral, including edges; no nearest-cell substitution.
    corners = c['corners']
    signs = [(b[0]-a[0])*(lat-a[1])-(b[1]-a[1])*(lon-a[0]) for a,b in zip(corners, corners[1:]+corners[:1])]
    return any(v != 0 for v in signs) and (all(v >= 0 for v in signs) or all(v <= 0 for v in signs))


@router.get('/{package_id}/point')
def point(request: Request, package_id: str, run: str, validUtc: str, cutoffUtc: str, generation: int, lat: float, lon: float, revision: str | None = None):
    def read():
        if not number(lat) or not number(lon) or not -90 <= lat <= 90 or not -180 <= lon <= 180:
            raise ValueError()
        data = slice_read(package_id, run, validUtc, cutoffUtc, generation)
        if revision is not None and revision != data["provenance"]["revision"]:
            raise ValueError()
        return response(data, sorted([c for c in data['cells'] if contains(c, lon, lat)], key=lambda c: c['index'])[:1])
    return guard(request, read)


@router.get('/{package_id}/area')
def area(request: Request, package_id: str, run: str, validUtc: str, cutoffUtc: str, generation: int, west: float, south: float, east: float, north: float, revision: str | None = None):
    def read():
        if not all(number(v) for v in (west, south, east, north)) or not -180 <= west <= east <= 180 or not -90 <= south <= north <= 90:
            raise ValueError()
        data = slice_read(package_id, run, validUtc, cutoffUtc, generation)
        if revision is not None and revision != data["provenance"]["revision"]:
            raise ValueError()
        return response(data, [c for c in data['cells'] if west <= c['lon'] <= east and south <= c['lat'] <= north])
    return guard(request, read)
