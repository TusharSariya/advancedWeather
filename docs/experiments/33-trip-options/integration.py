"""Read-only upstream interface integration, with explicit synthetic interval holds."""
import copy
import importlib.util
import json
from datetime import timedelta
from pathlib import Path
from routing import evaluate, instant, stamp

ROOT = Path(__file__).resolve().parent


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT.parent / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    geometry = load('geometry3', '3-target-windows/proof.py')
    terrain = load('terrain4', '4-horizon-integration/proof.py')
    access = load('access32', '32-access-evidence/check.py')
    fixture = json.loads((ROOT / 'fixture.json').read_text())
    combined = terrain.build()
    assert combined['event_geometry'] == geometry.example()
    decision = instant(fixture['cutoff'])
    result = []
    # These reason codes are mapped explicitly. Unknown codes never grant access.
    access_map = {'ACCESS_VERIFIED': 'open', 'ACCESS_CLOSED': 'closed',
                  'GATE_RETURN_BLOCKED': 'closed', 'FERRY_MISSED': 'closed',
                  'STALE_EVIDENCE': 'stale'}
    for option, site in zip(fixture['options'][:2], ('stjohns', 'whitbourne')):
        trajectory = geometry.tracks.load(site)
        event = geometry.evaluate(site, trajectory, geometry.RUNS, True)
        spans = [[stamp(geometry.START + timedelta(seconds=a)),
                  stamp(geometry.START + timedelta(seconds=b))] for a,b in geometry.RUNS]
        scenario = copy.deepcopy(fixture['scenarios'][0])
        scenario['visible'][option['site']] = spans
        visit = access.BASE | dict(available=decision, expires=instant(fixture['return_by']),
            arrival=instant(evaluate(option, scenario, fixture['cutoff'], fixture['return_by'])['ready_utc']),
            exit=instant(fixture['return_by']), gate=instant(fixture['return_by']))
        for changes, expected in [({}, False), ({'closed': True}, False),
                                   ({'permission': None}, None),
                                   ({'available': decision + timedelta(seconds=1)}, None)]:
            code = access.decide(visit | changes, decision)
            scenario['access'][option['site']] = access_map.get(code, 'unknown')
            routed = evaluate(option, scenario, fixture['cutoff'], fixture['return_by'])
            assert routed['success'] is expected
            if not changes:
                assert routed['usable_minutes'] * 60 == event['usable_seconds'] == 720
                assert event['status'] == 'fail'
            result.append(dict(site=site, access_code=code, success=routed['success']))
        scenario['access'][option['site']] = 'open'
        # Actual clearance in the retained coarse terrain output remains unknown.
        rows = [r for r in combined['coarse_terrain_geometry']['rows'] if r['site'] == site]
        assert rows and all(r['actual_clearance'] == 'unknown' for r in rows)
        scenario['visible'][option['site']] = None
        routed = evaluate(option, scenario, fixture['cutoff'], fixture['return_by'])
        assert routed['success'] is None and routed['reason'] == 'visibility_unknown'
        # Explicit synthetic holds exercise terrain gating without interpolating samples.
        for bearing, altitude, expected in [(0,5,False), (90,5,None), (180,5,False)]:
            mask = terrain.profile('coastal-fixture', bearing)
            state = terrain.horizon.intersect(mask, altitude)
            scenario['visible'][option['site']] = spans if state == 'clear' else ([] if state == 'hidden' else None)
            routed = evaluate(option, scenario, fixture['cutoff'], fixture['return_by'])
            assert routed['success'] is expected
            if state == 'clear':
                assert routed['usable_minutes'] == 12
            elif state == 'hidden':
                assert routed['usable_minutes'] == 0
    print(json.dumps(dict(synthetic=True, access_geometry_results=result,
                         terrain='coarse unknown preserved; synthetic clear, hidden and unknown holds checked'), sort_keys=True))
    print('PASS #3 geometry and event durations, #4 terrain states, #32 access and cutoff, #33 routing integration')


if __name__ == '__main__':
    main()
