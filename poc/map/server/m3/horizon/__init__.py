"""Offline site evidence. Numerical terrain margins never establish visibility."""
import importlib.util
import json
import math
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[5]
EVIDENCE = ROOT / 'docs/experiments'
SITES = {'stjohns': (47.56, -52.71), 'whitbourne': (47.42, -53.55)}


def _read(path):
    return json.loads((EVIDENCE / path).read_text())


def site_evidence(site, latitude, longitude):
    """Exact-anchor lookup only; no nearest-town inheritance or CRS guessing."""
    result = dict(site=site, latitude=latitude, longitude=longitude,
                  coordinate_reference='WGS84 geographic input', terrain_cell=None,
                  terrain_coverage='unknown', actual_clearance='unknown',
                  buildings='unresolved', trees='unresolved', observer_height_m=None,
                  observer_height_datum=None, profile=None)
    if SITES.get(site) != (latitude, longitude):
        result['reason'] = 'unsupported exact anchor'
        return result
    observed = _read('20-elevation-coverage/observed.json')
    profiles = _read('21-horizon-mask/coarse-profiles.json')
    profile = profiles[site]
    result['profile'] = dict(source='PVGIS v5_3', url=profile['url'],
        received_utc=profile['received_utc'], source_issue_utc=None,
        valid_time_utc=None, vertical_datum=None, observer_height_compatibility='unverified',
        evidence_path='docs/experiments/21-horizon-mask/coarse-profiles.json',
        nominal_resolution_m=90)
    samples = [s for s in observed['samples'] if (s['lat'], s['lon']) == (latitude, longitude)
               and s['role'] == 'dtm' and s['valid'][5][5]]
    if not samples:
        result['reason'] = 'no retained valid paired cell at this anchor'
        return result
    dtm = samples[0]
    dsm = next(s for s in observed['samples'] if s['item'] == dtm['item']
               and s['role'] == 'dsm' and (s['lat'], s['lon']) == (latitude, longitude))
    if not dsm['valid'][5][5] or dtm['window_transform'] != dsm['window_transform'] or dtm['crs'] != dsm['crs']:
        result['reason'] = 'invalid paired grid'
        return result
    a, b, c, d, e, f, *_ = dtm['window_transform']
    corners = [[c+a*col+b*row, f+d*col+e*row] for col, row in [(5,5),(6,5),(6,6),(5,6),(5,5)]]
    item = next(i for q in observed['queries'].values() for i in q['response']['features'] if i['id'] == dtm['item'])
    result.update(terrain_coverage='retained paired centre pixel only', terrain_cell=dict(
        item_id=dtm['item'], horizontal_reference=dtm['crs'], height_datum='CGVD2013',
        footprint_projected=corners, resolution_m=dtm['resolution'],
        anchor_to_sample_location_m=0, anchor_to_cell_centre_m=None,
        distance_note='same query coordinate; projected subpixel position not retained',
        ground_m=dtm['values'][5][5], surface_m=dsm['values'][5][5],
        checked_utc=observed['checked_utc'], source_properties=item['properties'],
        raster_date=dtm['tags'].get('TIFFTAG_DATETIME'),
        source_issue_utc=None, first_available_utc=None,
        assets={role: item['assets'][role]['href'] for role in ('dtm','dsm')},
        evidence_path='docs/experiments/20-elevation-coverage/observed.json'))
    return result


def clearance_interval(altitude, low, high, *, supported=True, datum_compatible=True):
    """Explicit angular uncertainty bounds only, never coarse sample bounds."""
    values = (altitude, low, high)
    if (not supported or not datum_compatible or
        any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in values)
        or not -90 <= low <= high <= 90 or not -90 <= altitude <= 90):
        return {'result': 'unknown', 'clearance_interval_deg': None}
    interval = [altitude-high, altitude-low]
    return {'result': 'clear' if interval[0] > 0 else 'blocked' if interval[1] < 0 else 'uncertain',
            'clearance_interval_deg': interval}


def compare_trajectory(site, latitude, longitude, tracks):
    """Return per-instant coarse model comparisons with reusable site evidence."""
    evidence = site_evidence(site, latitude, longitude)
    spec = importlib.util.spec_from_file_location('retained_coarse', EVIDENCE/'21-horizon-mask/coarse.py')
    coarse = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(coarse)
    profile = _read('21-horizon-mask/coarse-profiles.json').get(site)
    rows = []
    for track in tracks:
        row = dict(track, actual_clearance='unknown', clearance_interval_deg=None)
        try:
            instant = datetime.fromisoformat(track['utc'].replace('Z', '+00:00'))
            if instant.utcoffset() is None or instant.utcoffset().total_seconds() != 0:
                raise ValueError('UTC required')
            row['local_time'] = instant.astimezone(ZoneInfo('America/St_Johns')).isoformat()
            if evidence['profile'] is None or track['site'] != site:
                raise ValueError('unsupported anchor or track site')
            if instant < datetime.fromisoformat(profile['received_utc']):
                raise ValueError('profile received after decision instant')
            row.update(coarse.compare(profile, track))
        except (ValueError, KeyError, TypeError) as error:
            row['reason'] = str(error)
        rows.append(row)
    return {'site_evidence': evidence, 'rows': rows,
            'kind': 'computed coarse geometry; actual clearance unknown'}
