"""Offline decoded-point validation. Never acquires data or interpolates time."""
from datetime import datetime
import math

ANCHORS = {'st-johns': [47.56, -52.71], 'whitbourne': [47.42, -53.55]}

def utc(value):
    if not isinstance(value, str) or not value.endswith('Z'):
        raise ValueError('UTC required')
    return datetime.fromisoformat(value.replace('Z', '+00:00'))

def validate(record, cutoff, valid):
    """Accept explicit decoder projection, not arbitrary raw GRIB bytes."""
    try:
        if record['product'] == 'era5':
            return {'status': 'historical-only', 'points': []}
        if record['product'] not in ('ecmwf-ifs', 'geps', 'reps') or record['synthetic'] is not False:
            raise ValueError()
        if record['field'] != 'tcc' or record['units'] != '%' or not record['member']:
            raise ValueError()
        run, release, receipt = [utc(record[k]) for k in ('initialization', 'release', 'receipt')]
        if not run <= release <= receipt <= utc(cutoff):
            return {'status': 'unavailable-at-cutoff', 'points': []}
        if utc(valid) != utc(record['valid']) or utc(valid) < run:
            return {'status': 'no-shared-validity', 'points': []}
        if utc(record['expires']) <= utc(cutoff):
            return {'status': 'stale', 'points': []}
        points = record['points']
        if len(points) != 2 or {p['site'] for p in points} != set(ANCHORS):
            raise ValueError()
        for point in points:
            if point['anchor'] != ANCHORS[point['site']]:
                raise ValueError()
            if type(point['value']) not in (int, float) or not math.isfinite(point['value']) or not 0 <= point['value'] <= 100:
                raise ValueError()
        return {'status': 'available', 'member': record['member'], 'valid': valid,
                'points': [{'site': p['site'], 'value': p['value']} for p in points]}
    except (KeyError, TypeError, ValueError):
        return {'status': 'malformed', 'points': []}
