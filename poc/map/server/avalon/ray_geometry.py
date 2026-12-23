"""Airless spherical sightlines through convex great-circle grid cells."""

from dataclasses import dataclass
from itertools import pairwise
import math


EARTH_RADIUS_M = 6_371_000.0
# Numerical tolerances for boundary classification, separate from cloud heights.
ANGULAR_TOLERANCE = 1e-12
DISTANCE_TOLERANCE_M = 1e-5


@dataclass(frozen=True)
class Layer:
    name: str
    base_m: float | None
    top_m: float | None

    def __post_init__(self):
        for height in (self.base_m, self.top_m):
            if height is not None and not math.isfinite(height):
                raise ValueError('Layer heights must be finite')
        if self.base_m is not None and self.top_m is not None and self.base_m >= self.top_m:
            raise ValueError('Layer base must be below its top')


@dataclass(frozen=True)
class Cell:
    cell_id: str
    # Ordered convex footprint vertices (latitude, longitude), in degrees.
    corners_deg: tuple[tuple[float, float], ...]
    layers: tuple[Layer, ...]


@dataclass(frozen=True)
class Segment:
    cell_id: str | None
    entry_m: float
    exit_m: float
    cloud_layers: tuple[str, ...] = ()
    unknown_layers: tuple[str, ...] = ()
    grid_gap: str | None = None

    @property
    def length_m(self):
        return self.exit_m - self.entry_m

    @property
    def known(self):
        return self.grid_gap is None and not self.unknown_layers


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b):
    x, y, z = a
    u, v, w = b
    return y * w - z * v, z * u - x * w, x * v - y * u


def _basis(lat_deg, lon_deg):
    if not -90 <= lat_deg <= 90 or not math.isfinite(lon_deg):
        raise ValueError('Invalid latitude or longitude')
    lat, lon = map(math.radians, (lat_deg, lon_deg))
    east = (-math.sin(lon), math.cos(lon), 0.0)
    north = (-math.sin(lat) * math.cos(lon), -math.sin(lat) * math.sin(lon), math.cos(lat))
    return _cross(east, north), north, east


def _normals(cell):
    vertices = [_basis(*corner)[0] for corner in cell.corners_deg]
    if len(vertices) < 3:
        raise ValueError('A cell needs at least three distinct corners')
    center = tuple(map(sum, zip(*vertices)))
    for a, b in pairwise([*vertices, vertices[0]]):
        edge = _cross(a, b)
        length = math.hypot(*edge)
        if length < ANGULAR_TOLERANCE:
            raise ValueError('Cell edge is degenerate')
        orientation = math.copysign(1.0, _dot(edge, center))
        normal = tuple(orientation * value / length for value in edge)
        if _dot(normal, center) <= ANGULAR_TOLERANCE or any(
            _dot(normal, vertex) < -ANGULAR_TOLERANCE for vertex in vertices
        ):
            raise ValueError('Cell must be a convex great-circle polygon')
        yield normal


def _cell_interval(cell, up, observer_radius_m, direction, end_m):
    enter, leave = 0.0, end_m
    on_edge = False
    for normal in tuple(_normals(cell)):
        offset = _dot(normal, up) * observer_radius_m
        slope = _dot(normal, direction)
        if abs(slope) <= ANGULAR_TOLERANCE:
            if offset < -DISTANCE_TOLERANCE_M:
                return None
            on_edge |= abs(offset) <= DISTANCE_TOLERANCE_M
        elif slope > 0:
            enter = max(enter, -offset / slope)
        else:
            leave = min(leave, -offset / slope)
    if leave - enter > DISTANCE_TOLERANCE_M:
        return enter, leave, on_edge
    return None


def _shell_distance(observer_radius_m, up_component, height_above_observer_m):
    # The positive quadratic root, rationalized to avoid subtracting large radii.
    delta = height_above_observer_m * (2 * observer_radius_m + height_above_observer_m)
    if delta == 0:
        return 0.0
    slope = observer_radius_m * up_component
    return delta / (math.sqrt(slope * slope + delta) + slope)


def _ordered_edges(edges):
    start, *interior, stop = sorted(edges)
    result = [start]
    for edge in interior:
        if edge - result[-1] > DISTANCE_TOLERANCE_M and stop - edge > DISTANCE_TOLERANCE_M:
            result.append(edge)
    return [*result, stop]


def _layer_segments(cell, entry_m, exit_m, shell_distance, observer_height_m, ceiling_m):
    intervals = []
    edges = [entry_m, exit_m]
    for layer in cell.layers:
        lower_m = observer_height_m if layer.base_m is None else max(observer_height_m, layer.base_m)
        upper_m = ceiling_m if layer.top_m is None else min(ceiling_m, layer.top_m)
        if lower_m >= upper_m:
            continue
        start = max(entry_m, shell_distance(lower_m))
        stop = min(exit_m, shell_distance(upper_m))
        if stop - start > DISTANCE_TOLERANCE_M:
            edges.extend((start, stop))
            intervals.append((start, stop, layer))

    for start, stop in pairwise(_ordered_edges(edges)):
        midpoint = (start + stop) / 2
        known, unknown = [], []
        for lower, upper, layer in intervals:
            if lower < midpoint < upper:
                names = unknown if layer.base_m is None or layer.top_m is None else known
                names.append(layer.name)
        yield Segment(cell.cell_id, start, stop, tuple(known), tuple(unknown))


def trace_ray(
    *, lat_deg, lon_deg, observer_height_m, azimuth_deg, elevation_deg,
    ceiling_m, cells, radius_m=EARTH_RADIUS_M,
):
    """Return ordered segments from the observer to the specified altitude.

    All heights are radial metres above the same spherical datum. Entry and
    exit are slant metres from the observer. Cells contain resolved synthetic
    cloud slabs or explicit unknown bounds. An empty layer tuple denotes a
    column supplied as unoccupied for this trace. Omit a cropped footprint.
    """
    if not all(map(math.isfinite, (radius_m, observer_height_m, ceiling_m, azimuth_deg))):
        raise ValueError('Radius, heights and azimuth must be finite')
    if radius_m <= 0 or radius_m + observer_height_m <= 0 or ceiling_m <= observer_height_m:
        raise ValueError('Require positive radii and a ceiling above the observer')
    if not 0 <= elevation_deg <= 90:
        raise ValueError('Elevation must be between horizon and zenith')

    up, north, east = _basis(lat_deg, lon_deg)
    bearing = math.radians(azimuth_deg % 360)
    elevation = math.radians(elevation_deg)
    vertical = math.sin(elevation)
    horizontal = 0.0 if elevation_deg == 90 else math.cos(elevation)
    direction = tuple(
        vertical * u + horizontal * (math.cos(bearing) * n + math.sin(bearing) * e)
        for u, n, e in zip(up, north, east)
    )
    observer_radius_m = radius_m + observer_height_m

    def shell_distance(height_m):
        return _shell_distance(observer_radius_m, vertical, height_m - observer_height_m)

    end_m = shell_distance(ceiling_m)
    edges = [0.0, end_m]
    crossed = []
    cell_ids = set()
    for cell in cells:
        if cell.cell_id in cell_ids or len({layer.name for layer in cell.layers}) != len(cell.layers):
            raise ValueError('Cell IDs and layer names within a cell must be unique')
        cell_ids.add(cell.cell_id)
        interval = _cell_interval(cell, up, observer_radius_m, direction, end_m)
        if interval is not None:
            enter, leave, on_edge = interval
            crossed.append((enter, leave, on_edge, cell))
            edges.extend((enter, leave))

    segments = []
    for start, stop in pairwise(_ordered_edges(edges)):
        midpoint = (start + stop) / 2
        active = [(cell, on_edge) for enter, leave, on_edge, cell in crossed if enter < midpoint < leave]
        if sum(not on_edge for _, on_edge in active) > 1:
            raise ValueError('Crossed grid cells overlap')
        if not active or any(on_edge for _, on_edge in active):
            gap = 'cell_boundary' if active else 'outside_grid'
            segments.append(Segment(None, start, stop, grid_gap=gap))
        else:
            cell, _ = active[0]
            segments.extend(_layer_segments(
                cell, start, stop, shell_distance, observer_height_m, ceiling_m,
            ))
    return tuple(segments)
