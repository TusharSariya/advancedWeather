"""Deterministic simulated fields; no provider IO or forecast skill claim."""
import hashlib
import math
import struct
from functools import lru_cache
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from poc.map.scene.generate import BOUNDS, stamp

VERSION = 1
router = APIRouter()
GRID = dict(crs='EPSG:3857', width=256, height=256, bounds=BOUNDS,
            bounds_crs='EPSG:4326', order='row-major-northwest')
SPECS = {
    'cloud_low': ('%', 0, 100), 'cloud_middle': ('%', 0, 100),
    'cloud_high': ('%', 0, 100), 'cloud_total': ('%', 0, 100),
    'fog': ('flag', 0, 1), 'visibility': ('km', 0, 50),
    'temperature': ('°C', -40, 40), 'dew_point': ('°C', -50, 40),
    'relative_humidity': ('%', 0, 100), 'precipitation': ('mm/h', 0, 30),
    'wind_east': ('m/s', -50, 50), 'wind_north': ('m/s', -50, 50),
    'transparency': ('index', 0, 1), 'seeing': ('arcsec', 0.3, 8),
    'aerosol_optical_depth': ('1', 0, 3), 'smoke': ('flag', 0, 1),
}
LEVELS = [0, 100, 500, 1500]


def check(scenario, frame, field=None, level=0):
    if scenario not in ('A', 'B') or frame not in range(19) or level not in LEVELS or (field is not None and field not in SPECS):
        raise HTTPException(422, 'Unsupported field selection')


def values(scenario, frame, c, r, level=0, field=None):
    """O(1) cell calculation; reproduces v1 cloud/fog without generating a frame."""
    noise = (c//5*73 + r//5*151 + 17*31) % 19 - 9
    distance = abs(c - ((r//3 + (r-128)**2//180 + 6*frame + 17) % 256))
    total = max(0, min(100, 100-3*distance+noise))
    fog = int((c-190-frame)**2//3 + (r-160+2*frame)**2 < 1700+noise*60)
    if r == 0 and c < 5:
        total, fog = [(100,1),(0,0),(None,0),(0,None),(None,None)][c]
    if frame == 6 and (c,r) in ((234,198),(209,204)):
        total, fog = (80,1) if c == 234 else (20,0)
    wave = (1+math.sin(c/29 + r/41-frame/4))/2
    if scenario == 'B' and total is not None:
        total = round(10+45*wave, 3)
        if (frame,c,r) == (6,234,198): total = 30
    low, middle, high = [(total*f if total is not None else None) for f in (.75,.625,.125)]
    temperature = -3 + 6*wave - level*.0065
    humidity = 70 + 27*wave
    def sample(name):
        if name == 'cloud_middle' and (c,r,level) == (234,198,500): return None
        if (frame,c,r,level) == (6,234,198,0):
            if name == 'wind_east': return 4
            if name == 'wind_north': return 0
        # Lazy branches avoid evaluating unrelated physical fields for raster reads.
        if name == 'cloud_low': return low
        if name == 'cloud_middle': return middle
        if name == 'cloud_high': return high
        if name == 'cloud_total': return total
        if name == 'fog': return fog
        if name == 'visibility': return 1+39*(1-wave)
        if name == 'temperature': return temperature
        if name == 'dew_point': return temperature-(100-humidity)/5
        if name == 'relative_humidity': return humidity
        if name == 'precipitation': return max(0,(wave-.7)*12)
        if name == 'wind_east': return 4+3*math.sin(r/35-frame/5)+level/500
        if name == 'wind_north': return 3*math.cos(c/40+frame/6)
        if name == 'transparency': return 1-.7*wave
        if name == 'seeing': return .7+3*wave
        if name == 'aerosol_optical_depth': return .03+.3*wave
        if name == 'smoke': return int(wave>.9)
        raise ValueError('Unsupported field')
    def rounded(name):
        value = sample(name)
        return round(value,4) if value is not None else None
    return rounded(field) if field is not None else {k: rounded(k) for k in SPECS}



def metadata(scenario, frame, field, level):
    unit, lo, hi = SPECS[field]
    return dict(version=2, simulated=True, scenario=scenario, frame=frame,
        valid_utc=stamp(frame), release_utc=None, actual_availability_utc=None,
        field=field, unit=unit, range=[lo,hi], level_m_agl=level, grid=GRID,
        encoding='float32-le+uint8-validity', byte_count=327680)


def validate(meta, body):
    expected = metadata(meta['scenario'], meta['frame'], meta['field'], meta['level_m_agl'])
    if any(meta.get(k) != v for k,v in expected.items()): raise ValueError('Invalid metadata')
    if len(body) != 327680: raise ValueError('Invalid byte count')
    lo, hi = meta['range']
    for i, (value,) in enumerate(struct.iter_unpack('<f', body[:262144])):
        mask = body[262144+i]
        if mask not in (0,1) or not math.isfinite(value) or (mask and not lo <= value <= hi):
            raise ValueError('Invalid value or validity')
    if meta.get('sha256') != hashlib.sha256(body).hexdigest(): raise ValueError('Invalid hash')


@lru_cache(maxsize=24)
def raster(scenario, frame, field, level=0):
    check(scenario, frame, field, level)
    data, mask = bytearray(), bytearray()
    for r in range(256):
        for c in range(256):
            v = values(scenario,frame,c,r,level,field)
            data.extend(struct.pack('<f', v if v is not None else 0))
            mask.append(int(v is not None))
    body = bytes(data+mask)
    meta = metadata(scenario,frame,field,level)
    meta['sha256'] = hashlib.sha256(body).hexdigest()
    validate(meta,body)
    return meta,body


@router.get('/catalogue')
def catalogue():
    return dict(version=2, simulated=True, scenarios=['A','B'], grid=GRID,
        frames=[dict(index=i, valid_utc=stamp(i)) for i in range(19)],
        levels_m_agl=LEVELS, fields=[dict(id=k,unit=v[0],range=list(v[1:])) for k,v in SPECS.items()],
        raster_bytes=327680, full_matrix_bytes=796917760)


@router.get('/slice/{scenario}/{frame}/{field}')
def slice_meta(scenario: str, frame: int, field: str, level: int=0):
    return raster(scenario,frame,field,level)[0]


@router.get('/raster/{scenario}/{frame}/{field}')
def slice_body(scenario: str, frame: int, field: str, level: int=0):
    meta,body = raster(scenario,frame,field,level)
    return Response(body, media_type='application/octet-stream', headers={'ETag': '"'+meta['sha256']+'"'})


@router.get('/point/{scenario}/{frame}')
def point(scenario: str, frame: int, c: int, r: int, level: int=0):
    check(scenario,frame,level=level)
    if c not in range(256) or r not in range(256): raise HTTPException(422,'Outside grid')
    data = values(scenario,frame,c,r,level)
    return dict(version=2,simulated=True,scenario=scenario,frame=frame,valid_utc=stamp(frame),
        c=c,r=r,level_m_agl=level,values=data,validity={k:v is not None for k,v in data.items()})


@router.get('/series/{scenario}')
def series(scenario: str, c: int, r: int, level: int=0):
    return [point(scenario,i,c,r,level) for i in range(19)]


@router.get('/profile/{scenario}/{frame}')
def profile(scenario: str, frame: int, c: int, r: int):
    return [point(scenario,frame,c,r,level) for level in LEVELS[1:]]
