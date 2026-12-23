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


HORIZON_TRACE_VERSION = 'avalon-horizon/v1'
AIRLESS = 'geometric airless; true bearing clockwise from north'
CONTEXT_DISTANCE_M = 100_000
DECEMBER_JUPITER = frozenset((
    '2026-12-22T22:00:00Z', '2026-12-23T00:00:00Z',
    '2026-12-23T03:30:00Z', '2026-12-23T06:00:00Z',
))


def directional_position(spec, valid, mode, now):
    """Choose an exact, site-bound airless sample with its source and accuracy."""
    from .event_geometry import sky_track

    track = sky_track(spec, valid, mode, now=now)
    for point in track['points']:
        if point['valid_utc'] == valid:
            return dict(point, site=spec.site.id, convention=AIRLESS,
                        source=track['provenance']['source'],
                        frame=track['provenance']['frame'],
                        replay_eligible=track['replay_eligible'],
                        uncertainty_deg=None), None
    if spec.target == 'jupiter' and mode == 'reference' and valid in DECEMBER_JUPITER:
        from m3.trajectory import position

        row = position(spec.site.id.replace('-', ''), valid)
        if (row['status'] == 'available'
                and row['coordinates'] == (spec.site.latitude_deg, spec.site.longitude_deg)):
            return dict(site=spec.site.id, valid_utc=valid, convention=AIRLESS,
                        azimuth_deg=row['azimuth_deg'],
                        altitude_deg=row['altitude_deg'], frame=row['frame'],
                        source='#387 ' + row['source'], replay_eligible=False,
                        uncertainty_deg=None), None
    return None, track['reason']


def horizon_trace(site, target, valid, position, sector=None):
    """Compare the nominal target angle against a compatible terrain interval."""
    from dataclasses import asdict

    matches = (position is not None and sector is not None
               and sector.get('site') == asdict(site) and sector.get('valid_utc') == valid
               and sector.get('convention') == AIRLESS and position['convention'] == AIRLESS
               and position['valid_utc'] == valid and position['site'] == site.id
               and sector.get('bearing_deg') == position['azimuth_deg']
               and isinstance(sector.get('gaps'), (list, tuple)))
    bounds = sector.get('bounds_deg') if matches else None
    if (not isinstance(bounds, (list, tuple)) or len(bounds) != 2
            or any(type(x) not in (int, float) or not -90 <= x <= 90 for x in bounds)
            or bounds[0] > bounds[1]):
        bounds = None
    gaps = list(sector['gaps']) if matches else ['missing_terrain_sector']
    if bounds is None and not gaps:
        gaps.append('missing_angular_bounds')
    status = 'unknown'
    if bounds is not None:
        altitude = position['altitude_deg']
        if altitude < bounds[0]:
            status = 'blocked'
        elif altitude <= bounds[1]:
            status = 'uncertain'
        elif not gaps:
            status = 'clear'
    return dict(version=HORIZON_TRACE_VERSION, site=asdict(site), target=target,
                valid_utc=valid, position=position, convention=AIRLESS, status=status,
                bounds_deg=list(bounds) if bounds is not None else None, gaps=gaps,
                terrain_source=sector.get('source') if matches else None)


def bearing_cells(cells, site, bearing):
    """Use native polygons over a fixed surface distance along the true bearing."""
    from .ray_geometry import (ANGULAR_TOLERANCE, EARTH_RADIUS_M, Cell, _basis, _dot,
                               _normals, trace_ray)

    polygons = [Cell(cell['index'], tuple((lat, lon) for lon, lat in cell['corners']), ())
                for cell in cells]
    lat, lon = site.latitude_deg, site.longitude_deg
    up, _, _ = _basis(lat, lon)
    overhead = []
    for polygon in polygons:
        offsets = [_dot(normal, up) for normal in _normals(polygon)]
        if min(offsets) >= -ANGULAR_TOLERANCE:
            overhead.append((polygon.cell_id, min(offsets) > ANGULAR_TOLERANCE))
    anchor = overhead[0][0] if len(overhead) == 1 and overhead[0][1] else None
    overhead_gap = None if anchor is not None else ('cell_boundary' if overhead else 'outside_grid')
    # A tangent line's slant distance is R tan(theta). Convert it back to arc
    # metres for the surface strip. Cloud interception uses no part of this ray.
    angle = CONTEXT_DISTANCE_M / EARTH_RADIUS_M
    ceiling = EARTH_RADIUS_M / math.cos(angle) - EARTH_RADIUS_M
    segments = trace_ray(lat_deg=lat, lon_deg=lon, observer_height_m=0, azimuth_deg=bearing,
                         elevation_deg=0, ceiling_m=ceiling, cells=polygons)

    def arc(distance):
        return round(EARTH_RADIUS_M * math.atan2(distance, EARTH_RADIUS_M), 3)

    return anchor, overhead_gap, [
        dict(cell_id=segment.cell_id, start_m=arc(segment.entry_m),
             end_m=arc(segment.exit_m), gap=segment.grid_gap) for segment in segments
    ]
