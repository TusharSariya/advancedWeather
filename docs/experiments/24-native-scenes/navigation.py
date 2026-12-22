"""Offline ABI fixed-grid ellipsoid navigation; angles radians, lengths metres."""
import math


def navigate(x, y, metadata):
    """Return (geodetic latitude, longitude) degrees, or None off Earth disk.

    Requires decoded CF parameters from the individual file, never inferred
    from a satellite name. Supports ABI sweep=x only.
    """
    a = float(metadata['semi_major_axis'])
    b = float(metadata['semi_minor_axis'])
    height = float(metadata['perspective_point_height'])
    lon = float(metadata['longitude_of_projection_origin'])
    if metadata['sweep_angle_axis'] != 'x':
        raise ValueError('unsupported sweep')
    if not all(math.isfinite(v) for v in (a, b, height, lon, x, y)):
        raise ValueError('nonfinite navigation')
    if not (a >= b > 0 and height > 0 and abs(x) < math.pi/2 and abs(y) < math.pi/2):
        raise ValueError('invalid navigation')
    H = height + a
    A = math.sin(x)**2 + math.cos(x)**2 * (math.cos(y)**2 + a*a/b/b * math.sin(y)**2)
    B = -2 * H * math.cos(x) * math.cos(y)
    C = H*H-a*a
    disc = B*B - 4*A*C
    if disc < 0:
        return None
    r = (-B-math.sqrt(disc))/(2*A)
    sx, sy, sz = r*math.cos(x)*math.cos(y), -r*math.sin(x), r*math.cos(x)*math.sin(y)
    latitude = math.atan2(a*a*sz, b*b*math.hypot(H-sx, sy))
    longitude = math.radians(lon)-math.atan2(sy, H-sx)
    return math.degrees(latitude), (math.degrees(longitude)+180)%360-180


def classify(value, quality, good_quality, *, retrieved=True, valid=True, high_cloud=False):
    """Caller supplies product-specific decoded values; never assumes DQF=0."""
    if not retrieved or not valid or quality is None or quality not in good_quality:
        return {'top': 'unknown', 'lower_layer': 'unknown'}
    if value not in ('clear', 'cloudy'):
        value = 'unknown'
    return {'top': value, 'lower_layer': 'unknown' if high_cloud else value}
