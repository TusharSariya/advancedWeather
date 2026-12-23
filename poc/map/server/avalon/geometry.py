"""Allowlisted geometry of the retained Avalon map, independent of frame values."""

from dataclasses import dataclass
from functools import lru_cache
import hashlib
import json
import math

PROBE_VALID = '2026-12-23T01:00:00Z'


@dataclass(frozen=True)
class Grid:
    model: str
    native_grid: str
    spacing_degrees: float
    cell_count: int
    digest: str
    fields: tuple[str, ...]


GRIDS = {
    'avalon-hrdps-surface-v1': Grid(
        'hr', 'hrdps-continental', .0225, 4096,
        '9181bd5521f1a487ce1cd93907c14ba0c3fcd657372c5bffc968e02762e95c09',
        ('cloud', 'wind', 'humidity', 'temperature'),
    ),
    'avalon-hrdps-precip-v1': Grid(
        'hr', 'hrdps-continental', .0225, 4096,
        '875e9da56c4a978dab5f37e8999ee53047687a89f39a61cdd2b6479f42ba091e',
        ('precipitation',),
    ),
    'avalon-wn3-res-0p1-v1': Grid(
        'wn', 'res_0p1', .1, 546,
        '141de0a923a629158ae1e923743e62284d49d9a9e389cf187d6addf6c26a8426',
        ('cloud', 'low', 'mid', 'high', 'wind', 'humidity', 'temperature', 'precipitation'),
    ),
}


def _position(lon, lat):
    if (
        type(lon) not in (int, float) or type(lat) not in (int, float)
        or not -180 <= lon <= 360 or not -90 <= lat <= 90
        or not math.isfinite(lon) or not math.isfinite(lat)
    ):
        raise ValueError('Invalid retained position')
    # Accept the provider longitude convention and publish WGS84. Quantize
    # well below the footprint tolerance to tolerate projection roundoff.
    return [round(float(lon - 360 if lon > 180 else lon), 10), round(float(lat), 10)]


def _rows(cells, count):
    if not isinstance(cells, list) or len(cells) != count:
        raise ValueError('Incomplete grid')
    rows = []
    for cell in cells:
        index = cell['index']
        if type(index) is not int or index < 0 or len(cell['corners']) != 4:
            raise ValueError('Invalid retained cell')
        rows.append([index, *_position(cell['lon'], cell['lat']),
                     [_position(*pos) for pos in cell['corners']]])
    return sorted(rows, key=lambda row: row[0])


@lru_cache(maxsize=len(GRIDS))
def _document(version, payload):
    grid = GRIDS[version]
    return dict(gridVersion=version, model=grid.model, nativeGrid=grid.native_grid,
                spacingDegrees=grid.spacing_degrees,
                cells=[dict(index=i, lon=x, lat=y, corners=corners)
                       for i, x, y, corners in json.loads(payload)])


# Each entry is keyed by an allowlisted version. An immutable canonical
# payload can outlive a forecast; it carries no values, times or provenance.
_payloads = {}


def frame_grid_version(model, field, frame):
    """Return a version only when the full footprint matches the audited crop."""
    if 'why' in frame:
        return None
    for version, grid in GRIDS.items():
        if grid.model != model or field not in grid.fields:
            continue
        try:
            rows = _rows(frame.get('cells'), grid.cell_count)
        except (KeyError, TypeError, ValueError):
            return None
        payload = json.dumps(rows, separators=(',', ':')).encode()
        if hashlib.sha256(payload).hexdigest() == grid.digest:
            _payloads[version] = payload
            return version
    return None


def geometry_at(version):
    """Read a fixed local cache probe on cold start; no point-dependent inputs."""
    grid = GRIDS.get(version)
    if grid is None:
        return None
    if version not in _payloads:
        from .range_cache import grid_at

        for field in grid.fields:
            frame = grid_at(grid.model, field, PROBE_VALID)
            if frame_grid_version(grid.model, field, frame) == version:
                break
    payload = _payloads.get(version)
    return _document(version, payload) if payload is not None else None
