"""Synthetic geometric horizon experiment; no provider or ephemeris adapter."""
import csv
import math
from pathlib import Path

R = 6371000.0  # spherical fixture radius, metres
ROOT = Path(__file__).parent


def sea(height):
    if height < 0:
        raise ValueError('sea observer must be above water')
    return -math.degrees(math.acos(R / (R + height)))


def angle(height, distance, curved=False):
    if distance <= 0:
        raise ValueError('distance must be positive')
    # Local tangent approximation; test domain <= 10 km.
    return math.degrees(math.atan2(height - (distance**2 / (2 * R) if curved else 0), distance))


def mask(bearing, observer=(0, 0), leaf=True, missing=False,
         datum='synthetic-level', ground_datum='synthetic-level', curved=False):
    known_datums = {'synthetic-level'}
    if datum not in known_datums or ground_datum not in known_datums or datum != ground_datum:
        raise ValueError('unknown or mismatched vertical datum; conversion required upstream')
    bearing %= 360
    # Analytic finite-width objects ensure rays cannot skip narrow ridges.
    # x east, y north. Heights already relative to instrument.
    objects = [(0, 100, 4, 10, 'ridge'), (20, 20, 1, 8 if leaf else 3, 'tree')]
    # Trace synthetic level ground with increasingly coarse distance spacing.
    candidates = [(angle(0,d,curved),)*3 + ('ground',) for d in distances()]
    for x, y, radius, height, source in objects:
        dx, dy = x-observer[0], y-observer[1]
        distance = math.hypot(dx, dy)
        az = math.degrees(math.atan2(dx, dy)) % 360
        delta = (bearing-az+180) % 360 - 180
        if abs(delta) <= math.degrees(math.asin(radius/distance)):
            nominal = angle(height, distance, curved)
            low = angle(height-.5, distance+1, curved)
            high = angle(height+.5, max(.01, distance-1), curved)
            candidates.append((nominal, low, high, source))
    nominal = max(candidates, key=lambda c: c[0])
    return {'bearing_deg': bearing, 'elevation_deg': nominal[0],
            'low_deg': max(c[1] for c in candidates),
            'high_deg': max(c[2] for c in candidates),
            'source': nominal[3],
            'distance_m': 0 if nominal[3]=='ground' else next(math.hypot(x-observer[0], y-observer[1]) for x,y,r,h,s in objects if s==nominal[3]),
            'coverage': 'unknown' if missing else 'synthetic-complete'}


def circular(rows, bearing):
    """Linear periodic interpolation, only for resolved smooth sample intervals."""
    rows = sorted(rows, key=lambda row: row['bearing_deg'])
    bearing %= 360
    for left, right in zip(rows, rows[1:] + [dict(rows[0], bearing_deg=rows[0]['bearing_deg']+360)]):
        b = bearing if bearing >= left['bearing_deg'] else bearing+360
        if left['bearing_deg'] <= b <= right['bearing_deg']:
            f = (b-left['bearing_deg'])/(right['bearing_deg']-left['bearing_deg'])
            return {key: (1-f)*left[key]+f*right[key] for key in ('elevation_deg','low_deg','high_deg')} | {'coverage': 'unknown' if 'unknown' in (left['coverage'],right['coverage']) else 'synthetic-complete'}
    raise ValueError('empty mask')


def intersect(row, altitude, radius=0):
    if radius < 0:
        raise ValueError('negative disk radius')
    if row['coverage']=='unknown':
        return 'unknown'
    if altitude-radius > row['high_deg']:
        return 'clear'
    if altitude+radius < row['low_deg']:
        return 'hidden'
    return 'partial-or-uncertain'


def distances():
    return list(range(1,101)) + list(range(110,1001,10)) + list(range(1100,10001,100))


def main():
    # Full integer bearings plus explicit narrow-object edge refinement.
    bearings = set(range(360))
    for x,y,r in [(0,100,4),(20,20,1)]:
        center = math.degrees(math.atan2(x,y))
        width = math.degrees(math.asin(r/math.hypot(x,y)))
        for edge in (center-width, center+width):
            bearings.update((round((edge+offset)%360,8) for offset in (-.01,0,.01)))
    rows = [mask(b) for b in sorted(bearings)]
    with (ROOT/'mask.csv').open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader(); writer.writerows(rows)
    with (ROOT/'targets.csv').open() as f, (ROOT/'intersections.csv').open('w',newline='') as out:
        reader = csv.DictReader(f)
        writer = csv.DictWriter(out, fieldnames=reader.fieldnames+['result'], lineterminator="\n")
        writer.writeheader()
        for row in reader:
            horizon = mask(float(row['bearing_deg']), observer=(float(row['east_m']),0), leaf=row['leaf']=='on', missing=row['coverage']=='unknown')
            writer.writerow(row | {'result': intersect(horizon,float(row['altitude_deg']),float(row['radius_deg']))})
    print(f'Wrote {len(rows)} synthetic horizon rows and target intersections')

if __name__ == '__main__':
    main()
