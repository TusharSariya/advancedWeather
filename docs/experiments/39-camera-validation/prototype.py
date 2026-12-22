"""Synthetic equidistant fisheye experiment, standard library only."""
import json
import math
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent

def utc(value):
    t = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if t.utcoffset() is None or t.utcoffset().total_seconds() != 0:
        raise ValueError('UTC required')
    return t


def project(star, epoch, yaw=0, scale=2):
    # Synthetic horizontal catalogue only: constant angular rates, not Gaia astrometry.
    dt = (utc(epoch) - utc(star['epoch'])).total_seconds()
    az = math.radians(star['az'] + star['az_rate'] * dt + yaw)
    radius = scale * (90 - star['alt'] - star['alt_rate'] * dt)
    return (radius * math.sin(az), radius * math.cos(az))


def calibrate(controls):
    angles, scales = [], []
    for c in controls:
        angles.append(math.degrees(math.atan2(c['x'], c['y'])) - c['az'])
        scales.append(math.hypot(c['x'], c['y']) / (90-c['alt']))
    yaw, scale = sum(angles)/len(angles), sum(scales)/len(scales)
    residual = max(abs(a-yaw) for a in angles)
    return yaw, scale, residual


def label(record, stars, detections, yaw, scale):
    reason = None
    if record['sensor_health'] != 'ok':
        reason = 'offline'
    elif record['clock_error_seconds'] is None or not 0 <= record['clock_error_seconds'] <= 2:
        reason = 'clock_uncertain'
    elif record['pointing_solution']['residual_deg'] > 4:
        reason = 'orientation_uncertain'
    elif record['weather_flags']:
        reason = record['weather_flags'][0]
    if reason:
        return dict(label='unknown', reason=reason, matches=0, misses=0, false_detections=0)
    lo, hi = record['sector']['azimuth_deg']
    bottom, top = record['sector']['altitude_deg']
    expected = []
    for s in stars:
        dt = (utc(record['utc_start'])-utc(s['epoch'])).total_seconds()
        if (lo <= s['az']+s['az_rate']*dt < hi and bottom <= s['alt']+s['alt_rate']*dt < top
                and s['passband'] == 'synthetic-R' and s['magnitude'] <= 5
                and record['exposure_seconds'] == 10 and record['gain'] == 1):
            expected.append(project(s, record['utc_start'], yaw, scale))
    unused = list(detections)
    matches = 0
    for x, y in expected:
        distances = [math.hypot(x-d[0], y-d[1]) for d in unused]
        if distances and min(distances) <= 1:
            unused.pop(distances.index(min(distances)))
            matches += 1
    return dict(label=('unknown' if not expected else 'clear' if matches == len(expected) else 'obscured'),
                reason='empty_catalogue' if not expected else 'star_counts', matches=matches,
                misses=len(expected)-matches, false_detections=len(unused))


def pair(a, b, cutoff):
    for r in (a, b):
        error = r.get('clock_error_seconds')
        if (isinstance(error, bool) or not isinstance(error, (int, float))
                or not math.isfinite(error) or error < 0):
            return 'quality_unknown'
    for r in (a, b):
        if r.get('available_at') is None or utc(r['available_at']) > utc(cutoff):
            return 'late_or_missing_receipt'
        if r['source_release_at'] and utc(r['source_release_at']) > utc(r['available_at']):
            return 'invalid_release'
        if utc(r['utc_end']) > utc(r['available_at']):
            return 'invalid_receipt'
        if (r['clock_error_seconds'] is None or r['clock_error_seconds'] < 0
                or r['sensor_health'] != 'ok' or r['weather_flags']):
            return 'quality_unknown'
    if a['site_alias'] == b['site_alias'] or a['sector'] != b['sector']:
        return 'direction_or_site_mismatch'
    starts = [utc(r['utc_start']) for r in (a,b)]
    ends = [utc(r['utc_end']) for r in (a,b)]
    if any(e <= s for s,e in zip(starts,ends)) or max(starts) >= min(ends):
        return 'no_overlap'
    mids = [s+(e-s)/2 for s,e in zip(starts,ends)]
    if abs((mids[0]-mids[1]).total_seconds()) + sum(r['clock_error_seconds'] for r in (a,b)) > 2:
        return 'clock_uncertain'
    return 'identifiable'


def run():
    fixture = json.loads((ROOT/'fixture.json').read_text())
    manifest = json.loads((ROOT.parent/'38-paired-camera-plan/manifest.json').read_text())
    yaw, scale, residual = calibrate(fixture['controls'])
    results = []
    for case in fixture['cases']:
        record = dict(manifest[0]['records'][case['instrument']], **case['overrides'])
        outcome = label(record, fixture['stars'], case['detections'], yaw, scale)
        results.append(dict(case=case['name'], site_alias=record['site_alias'], sector=record['sector'],
                            independent_label=case['independent_label'], **outcome))
    return dict(synthetic=True, yaw_deg=yaw, pixels_per_degree=scale,
                calibration_residual_deg=residual, results=results)

if __name__ == '__main__':
    print(json.dumps(run(), indent=2))
