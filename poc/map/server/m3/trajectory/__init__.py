"""Offline, low precision Jupiter geometry. No observing-success claims."""
from datetime import datetime, timezone
from math import sin, cos, atan2, asin, sqrt, radians, degrees
from zoneinfo import ZoneInfo

SITES = {'stjohns': (47.56, -52.71), 'whitbourne': (47.42, -53.55)}
COVERAGE = ('2026-12-01T00:00:00Z', '2027-02-01T00:00:00Z')


def utc(value):
    t = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if t.tzinfo is None:
        raise ValueError('UTC offset required')
    return t.astimezone(timezone.utc)


def orbit(n, i, w, a, e, m):
    n, i, w, m = map(radians, (n, i, w, m % 360))
    E = m
    for _ in range(12):
        E -= (E-e*sin(E)-m)/(1-e*cos(E))
    x, y = a*(cos(E)-e), a*sqrt(1-e*e)*sin(E)
    v, r = atan2(y, x), sqrt(x*x+y*y)
    return (r*(cos(n)*cos(v+w)-sin(n)*sin(v+w)*cos(i)),
            r*(sin(n)*cos(v+w)+cos(n)*sin(v+w)*cos(i)), r*sin(v+w)*sin(i))


def position(site, when):
    """Analytic approximate Jupiter; restricted operational coverage, not accuracy guarantee."""
    if site not in SITES:
        return {'status': 'unavailable', 'reason': 'unknown_site'}
    t = utc(when)
    if not utc(COVERAGE[0]) <= t <= utc(COVERAGE[1]):
        return {'status': 'unavailable', 'reason': 'outside_ephemeris_coverage'}
    d = (t-datetime(1999, 12, 31, tzinfo=timezone.utc)).total_seconds()/86400
    sun = orbit(0, 0, 282.9404+4.70935e-5*d, 1, .016709-1.151e-9*d, 356.0470+.9856002585*d)
    j = orbit(100.4542+2.76854e-5*d, 1.3030-1.557e-7*d, 273.8777+1.64505e-5*d,
              5.20256, .048498+4.469e-9*d, 19.8950+.0830853001*d)
    x,y,z = [a+b for a,b in zip(j,sun)]
    ob = radians(23.4393-3.563e-7*d)
    ye, ze = y*cos(ob)-z*sin(ob), y*sin(ob)+z*cos(ob)
    ra, dec = atan2(ye,x), atan2(ze,sqrt(x*x+ye*ye))
    lat,lon = SITES[site]
    jd = 2451543.5+d
    h = radians((280.46061837+360.98564736629*(jd-2451545)+lon)%360)-ra
    lat = radians(lat)
    alt = asin(sin(lat)*sin(dec)+cos(lat)*cos(dec)*cos(h))
    az = (degrees(atan2(sin(h), cos(h)*sin(lat)-sin(dec)/cos(dec)*cos(lat)))+180)%360
    return {'status': 'available', 'target': 'Jupiter', 'site': site, 'coordinates': SITES[site],
            'utc': t.isoformat(), 'local': t.astimezone(ZoneInfo('America/St_Johns')).isoformat(),
            'altitude_deg': degrees(alt), 'azimuth_deg': az, 'coverage': COVERAGE,
            'frame': 'approximate geocentric equatorial of date projected to local horizon',
            'altitude_convention': 'geometric airless; no parallax, terrain or refraction',
            'source': 'analytic two-body approximation v1; unverified precision',
            'released_at': None, 'received_at': None}


def sample(track, site, when):
    """Only exact samples; absent brackets never imply extrapolation."""
    t = utc(when)
    if any(row.get('site') != site for row in track):
        return {'status': 'unavailable', 'reason': 'wrong_site'}
    for row in track:
        if row.get('status') == 'available' and utc(row['utc']) == t:
            return row
    return {'status': 'unavailable', 'reason': 'absent_sample_or_brackets'}


def method_window(method, detection=None, sharpness=None):
    """#19 planet rule: detection and resolved detail are different evidence."""
    if method not in ('visual', 'telescope', 'camera'):
        raise ValueError('unsupported method')
    evidence = detection if method == 'visual' else sharpness
    return {'method': method, 'status': 'unknown' if evidence is None else ('pass' if evidence else 'fail')}
