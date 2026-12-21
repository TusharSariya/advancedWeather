"""Offline combined terrain contract. All site horizons are synthetic."""
import copy
import csv
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXPERIMENTS = ROOT.parent
spec = importlib.util.spec_from_file_location('horizon21', EXPERIMENTS/'21-horizon-mask/prototype.py')
horizon = importlib.util.module_from_spec(spec)
spec.loader.exec_module(horizon)


def profile(site, bearing, east_m=0):
    if site not in ('coastal-fixture', 'inland-fixture'):
        raise ValueError('unknown synthetic site')
    bearing %= 360
    # Explicit invented water sector. Missing data never select this branch.
    if site == 'coastal-fixture' and 170 <= bearing <= 190:
        dip = horizon.sea(2)
        return dict(bearing_deg=bearing, elevation_deg=dip, low_deg=dip,
                    high_deg=dip, source='synthetic-sea', distance_m=None,
                    coverage='synthetic-water', observer_height_m=2)
    return horizon.mask(bearing, observer=(east_m, 0), missing=80 <= bearing <= 100)


def window_summary(evidence):
    pairs = {}
    for row in evidence['samples']:
        pairs.setdefault(tuple(row[k] for k in ('region', 'point', 'item')), {})[row['role']] = row
    valid = missing = 0
    for pair in pairs.values():
        ground, surface = pair['dtm'], pair['dsm']
        for field in ('crs', 'transform', 'window_transform'):
            if ground[field] != surface[field]:
                raise ValueError('unmatched raster grids')
        for r in range(11):
            for c in range(11):
                if ground['valid'][r][c] and surface['valid'][r][c]:
                    if ground['values'][r][c] is None or surface['values'][r][c] is None:
                        raise ValueError('valid mask with missing value')
                    valid += 1
                else:
                    missing += 1
    return dict(paired_valid=valid, unresolved=missing,
                use='retained sample coverage only; no terrain-to-track join')


def build():
    samples = []
    # Artificial trajectory exercises sectors. It is independent of Jupiter.
    for site in ('coastal-fixture', 'inland-fixture'):
        for utc, bearing, altitude in [
            ('2027-01-10T00:00:00Z', 0, 5),
            ('2027-01-10T00:01:00Z', 180, -.02),
            ('2027-01-10T00:02:00Z', 90, 5),
            ('2027-01-10T00:03:00Z', 45, 5),
        ]:
            for east in (0, 3):
                row = profile(site, bearing, east)
                samples.append(dict(site=site, utc=utc, east_shift_m=east,
                    target_bearing_deg=bearing, target_altitude_deg=altitude,
                    horizon=row, point_result=horizon.intersect(row, altitude),
                    disk_result=horizon.intersect(row, altitude, .27)))
    with (EXPERIMENTS/'18-jupiter-track/tracks.csv').open() as f:
        tracks = list(csv.DictReader(f))
    overlays = []
    for row in tracks:
        assert 'true-north-clockwise' in row['convention'] and 'AIRLESS' in row['convention']
        site = {'stjohns':'coastal-fixture', 'whitbourne':'inland-fixture'}[row['site']]
        mask = profile(site, float(row['azimuth_deg']))
        overlays.append(row | dict(horizon_kind='synthetic scenario overlay',
            horizon=mask, result=horizon.intersect(mask, float(row['elevation_deg']))))
    evidence = json.loads((EXPERIMENTS/'20-elevation-coverage/observed.json').read_text())
    summary = window_summary(evidence)
    assert (summary['paired_valid'], summary['unresolved']) == (363,1452)
    changed = copy.deepcopy(evidence)
    changed['samples'][0]['crs'] = 'incompatible-fixture'
    try:
        window_summary(changed)
    except ValueError:
        pass
    else:
        raise AssertionError('incompatible raster grids accepted')
    assert [r['point_result'] for r in samples[:8]] == ['hidden','hidden','clear','clear','unknown','unknown','hidden','clear']
    assert [r['point_result'] for r in samples[8:]] == ['hidden','hidden','hidden','hidden','unknown','unknown','hidden','clear']
    assert samples[2]['disk_result'] == 'partial-or-uncertain'
    assert horizon.intersect(profile('coastal-fixture', 90),80) == 'unknown'
    def load(name, path):
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    geometry = load('target3', EXPERIMENTS/'3-target-windows/proof.py').example()
    coarse = load('coarse21', EXPERIMENTS/'21-horizon-mask/coarse.py').run()
    keyed = {(r['site'], r['utc']): r for r in coarse['rows']}
    assert len(keyed) == len(tracks) == 22
    for site in geometry['sites']:
        assert site['continuous']['status'] == 'fail'
        assert site['accumulated']['status'] == 'pass'
        assert site['continuous']['longest_continuous_seconds'] == 360
        assert site['accumulated']['usable_seconds'] == 720
        for point in site['trajectory']:
            row = keyed[(site['site'], point['utc'])]
            assert float(row['azimuth_deg']) == point['azimuth_deg']
            assert float(row['elevation_deg']) == point['elevation_deg']
    for row in coarse['rows']:
        assert row['actual_clearance'] == row['local_obstruction'] == row['access'] == 'unknown'
        assert row['observer_height_compatibility'] == 'unverified'
    return dict(status='offline geometry integration; field validation deferred',
                event_geometry=geometry, coarse_terrain_geometry=coarse,
                angle_convention='degrees; true north clockwise; geometric unrefracted',
                window_evidence=summary, synthetic_low_target=samples,
                computed_jupiter_with_synthetic_horizons=overlays)


if __name__ == '__main__':
    result = build()
    expected = json.loads((ROOT/'example.json').read_text())
    assert result == expected, 'retained output differs'
    assert build() == result, 'non-deterministic output'
    print('PASS 16 synthetic intersections, retained Jupiter overlays, raster coverage and negative grid test')
