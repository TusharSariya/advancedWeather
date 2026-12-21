"""Offline integration of retained Jupiter geometry and synthetic event quality."""
import copy
import importlib.util
import json
import math
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


tracks = module('jupiter_tracks', ROOT.parent / '18-jupiter-track/proof.py')
rules = module('event_rules', ROOT.parent / '19-event-windows/proof.py')
START = datetime(2027, 1, 10, 1, 30, tzinfo=timezone.utc)
END = datetime(2027, 1, 10, 2, tzinfo=timezone.utc)
RUNS = [[0, 360], [540, 900]]


def evaluate(site, trajectory, intervals, continuous):
    if site not in tracks.EXPECTED:
        raise ValueError('unsupported fixture site')
    if not trajectory or START not in trajectory or END not in trajectory:
        return {'status': 'unknown', 'reason': 'missing_ephemeris'}
    for instant, angles in trajectory.items():
        if (not isinstance(instant, datetime) or instant.tzinfo is None
                or instant.utcoffset() != timezone.utc.utcoffset(instant)
                or not isinstance(angles, (tuple, list)) or len(angles) != 2
                or any(type(value) not in (int, float) or not math.isfinite(value)
                       for value in angles)
                or not 0 <= angles[0] < 360 or not -90 <= angles[1] <= 90):
            return {'status': 'unknown', 'reason': 'invalid_ephemeris'}
    if intervals is None:
        return {'status': 'unknown', 'reason': 'missing_quality_intervals'}
    spans = rules.union(intervals, [0, 1800])
    lengths = [b-a for a,b in spans]
    return {
        'status': 'pass' if rules.duration(intervals, [0, 1800], 600, continuous) else 'fail',
        'usable_seconds': sum(lengths),
        'longest_continuous_seconds': max(lengths, default=0),
        'required_seconds': 600,
        'rule': 'continuous' if continuous else 'accumulated',
    }


def example():
    result = {'target_id': '599', 'method': 'visual_detection',
              'quality_evidence': 'synthetic accepted intervals',
              'convention': tracks.CONVENTION,
              'session_utc': [START.isoformat(), END.isoformat()],
              'interval_seconds_from_session_start': RUNS,
              'contacts': {'status': 'not_applicable', 'reason': 'Jupiter duration goal'},
              'sites': []}
    for site, lon, lat in [('stjohns', -52.71, 47.56), ('whitbourne', -53.55, 47.42)]:
        trajectory = tracks.load(site)
        result['sites'].append({
            'site': site, 'longitude_deg_east': lon, 'latitude_deg': lat,
            'observer_ellipsoid_height_m': 50, 'height_evidence': 'assumed',
            'trajectory': [{'utc': t.isoformat(), 'azimuth_deg': az, 'elevation_deg': el}
                           for t, (az, el) in trajectory.items() if START <= t <= END],
            'continuous': evaluate(site, trajectory, RUNS, True),
            'accumulated': evaluate(site, trajectory, RUNS, False),
            'missing_ephemeris': evaluate(site, {}, RUNS, True),
            'missing_quality': evaluate(site, trajectory, None, False),
        })
    return result


def main():
    tracks.main()
    rules.main()
    out = example()
    assert out == json.loads((ROOT / 'example.json').read_text())
    assert [r['utc'] for r in out['sites'][0]['trajectory']] == [r['utc'] for r in out['sites'][1]['trajectory']]
    for site in out['sites']:
        assert site['continuous']['status'] == 'fail'
        assert site['accumulated']['status'] == 'pass'
        assert site['continuous']['usable_seconds'] == 720
        assert site['continuous']['longest_continuous_seconds'] == 360
        assert site['missing_ephemeris']['status'] == site['missing_quality']['status'] == 'unknown'
        trajectory = tracks.load(site['site'])
        original = copy.deepcopy(trajectory)
        for continuous in [False, True]:
            evaluate(site['site'], trajectory, RUNS, continuous)
        assert trajectory == original
        assert evaluate(site['site'], trajectory, [[0,360],[0,360]], False)['status'] == 'fail'
        assert evaluate(site['site'], trajectory, [[0,360],[360,720]], True)['status'] == 'pass'
        assert evaluate(site['site'], trajectory, [], False)['status'] == 'fail'
        for instant in [START, END]:
            for invalid in [None, (), (1,), (1, 2, 3), (None, 10),
                            ('95', 24), (True, 24), (float('nan'), 24),
                            (95, float('inf')), (-1, 24), (360, 24), (95, 91)]:
                malformed = copy.deepcopy(trajectory)
                malformed[instant] = invalid
                for continuous in [False, True]:
                    assert evaluate(site['site'], malformed, RUNS, continuous) == {
                        'status': 'unknown', 'reason': 'invalid_ephemeris'}
        del trajectory[END]
        assert evaluate(site['site'], trajectory, RUNS, False)['status'] == 'unknown'
    print('PASS: two sites, unchanged UTC geometry, 720 accumulated / 360 continuous seconds, missing evidence unknown')


if __name__ == '__main__':
    main()
