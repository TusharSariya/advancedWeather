"""Bounded local terrain inspection geometry, not a clearance model."""
import math

SITES = {'st-johns': (-52.71, 47.56), 'whitbourne': (-53.55, 47.42)}


def selection(site, bearing):
    if site not in SITES or not math.isfinite(bearing):
        raise ValueError('Invalid town or bearing')
    return SITES[site], bearing % 360


def destination(origin, bearing, distance):
    lon, lat = map(math.radians, origin)
    angle = math.radians(bearing)
    delta = distance / 6371000
    phi = math.asin(math.sin(lat) * math.cos(delta) + math.cos(lat) * math.sin(delta) * math.cos(angle))
    lam = lon + math.atan2(math.sin(angle) * math.sin(delta) * math.cos(lat), math.cos(delta) - math.sin(lat) * math.sin(phi))
    return [math.degrees(lam), math.degrees(phi)]


def cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def subtract(a, b):
    return [a[0] - b[0], a[1] - b[1]]


def intersection(a, b, c, d):
    """Fraction along AB at a closed intersection, including collinear edges."""
    r, s, offset = subtract(b, a), subtract(d, c), subtract(c, a)
    denominator = cross(r, s)
    if abs(denominator) < 1e-18:
        if abs(cross(offset, r)) >= 1e-18:
            return None
        length = sum(v*v for v in r)
        if length == 0:
            return None
        points = [sum(x*y for x,y in zip(subtract(p,a),r))/length for p in (c,d)]
        lo, hi = max(0, min(points)), min(1, max(points))
        return lo if lo <= hi else None
    t, u = cross(offset, s) / denominator, cross(offset, r) / denominator
    return min(1,max(0,t)) if -1e-10 <= t <= 1+1e-10 and -1e-10 <= u <= 1+1e-10 else None


def inside_ring(point, ring):
    x, y = point
    inside = False
    for a,b in zip(ring,ring[1:]):
        if (a[1] > y) != (b[1] > y) and x < (b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]:
            inside = not inside
    return inside


def polygons(geometry):
    if geometry.get('type') == 'Polygon':
        result = [geometry['coordinates']]
    elif geometry.get('type') == 'MultiPolygon':
        result = geometry['coordinates']
    else:
        raise ValueError('Building geometry must be polygonal')
    if not result or len(result) > 1000:
        raise ValueError('Invalid polygon count')
    vertices = 0
    for polygon in result:
        if not polygon:
            raise ValueError('Empty polygon')
        for ring in polygon:
            vertices += len(ring)
            if len(ring) < 4 or ring[0] != ring[-1] or vertices > 100000:
                raise ValueError('Invalid ring')
            for coordinate in ring:
                if len(coordinate) != 2 or any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in coordinate):
                    raise ValueError('Invalid coordinate')
                if not -180 <= coordinate[0] <= 180 or not -90 <= coordinate[1] <= 90:
                    raise ValueError('Coordinate range')
    return result


def ray_distance(origin, bearing, geometry):
    """First horizontal footprint contact within 1 km; holes remain holes."""
    parts = polygons(geometry)
    for rings in parts:
        if inside_ring(origin,rings[0]) and not any(inside_ring(origin,hole) for hole in rings[1:]):
            return 0.0
    ray = [destination(origin,bearing,distance) for distance in range(0,1001,50)]
    for step,(a,b) in enumerate(zip(ray,ray[1:])):
        contacts = [t for rings in parts for ring in rings for c,d in zip(ring,ring[1:]) if (t:=intersection(a,b,c,d)) is not None]
        if contacts:
            return (step+min(contacts))*50
    return None
