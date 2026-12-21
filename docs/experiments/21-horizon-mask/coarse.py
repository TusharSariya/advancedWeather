"""Offline coarse terrain comparison. No local clearance or access inference."""
import csv
import json
import math
from pathlib import Path

ROOT = Path(__file__).parent
SITES = {'stjohns': (47.56, -52.71), 'whitbourne': (47.42, -53.55)}


def normalized(record, site):
    if site not in SITES or record['site'] != site:
        raise ValueError('wrong site')
    location = record['response']['inputs']['location']
    if (location['latitude'], location['longitude']) != SITES[site]:
        raise ValueError('wrong coordinates')
    result = {}
    for row in record['response']['outputs']['horizon_profile']:
        a, h = row['A'], row['H_hor']
        if not isinstance(a, (int, float)) or not isinstance(h, (int, float)):
            raise ValueError('missing angle')
        if not math.isfinite(a) or not math.isfinite(h) or not -180 <= a <= 180 or not -90 <= h <= 90:
            raise ValueError('invalid angle')
        north = (a + 180) % 360
        if north in result and result[north] != h:
            raise ValueError('conflicting endpoint')
        result[north] = h
    if set(result) != {i * 7.5 for i in range(48)}:
        raise ValueError('missing bearings')
    return result


def compare(record, track):
    """Return sampled bracket values and interpolated margin, never visibility."""
    profile = normalized(record, track['site'])
    if track['convention'] != 'deg;true-north-clockwise;topocentric;AIRLESS;UTC':
        raise ValueError('unsupported track convention')
    az, altitude = float(track['azimuth_deg']), float(track['elevation_deg'])
    if not math.isfinite(az) or not 0 <= az < 360 or not math.isfinite(altitude) or not -90 <= altitude <= 90:
        raise ValueError('invalid track angle')
    left = math.floor(az / 7.5) * 7.5
    right = (left + 7.5) % 360
    fraction = (az-left) / 7.5
    horizon = profile[left] + fraction * (profile[right]-profile[left])
    return dict(track, bracket_left_deg=left, bracket_right_deg=right,
                left_horizon_deg=profile[left], right_horizon_deg=profile[right],
                interpolated_terrain_deg=horizon, centre_margin_deg=altitude-horizon,
                local_obstruction='unknown', actual_clearance='unknown',
                observer_height_compatibility='unverified', access='unknown')


def run():
    profiles = json.loads((ROOT/'coarse-profiles.json').read_text())
    with (ROOT.parent/'18-jupiter-track/tracks.csv').open() as f:
        tracks = list(csv.DictReader(f))
    results = [compare(profiles[t['site']], t) for t in tracks]
    return {'kind': 'computed coarse geometry, unverified local clearance',
            'rows': results}


if __name__ == '__main__':
    print(json.dumps(run(), indent=2, sort_keys=True))
