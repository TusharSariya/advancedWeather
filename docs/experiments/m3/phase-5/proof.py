"""Offline #359 integration. Synthetic geometry/access never qualify real sites."""
import copy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from poc.map.server.m3.horizon import clearance_interval, site_evidence
from poc.map.server.m3.permission import evaluate_access
from poc.map.server.m3.lighting import evaluate

HERE = Path(__file__).resolve().parent

def compute():
    permission = json.loads((HERE.parent / 'permission/synthetic.json').read_text())
    lighting = json.loads((HERE.parent / 'lighting/fixture.json').read_text())['sites'][0]
    # Explicit new synthetic dates and east-sector assumptions, not provider updates.
    for key in ('regional', 'lamp', 'horizon'):
        lighting[key].update(issued_utc='2027-01-09T18:00:00Z',
            received_utc='2027-01-09T18:05:00Z', valid_start_utc='2027-01-09T00:00:00Z',
            valid_end_utc='2027-01-11T00:00:00Z')
    lighting['name'] = 'synthetic-site'
    lighting['horizon'].update(sector_deg=[80, 100], elevation_deg=10)
    target = dict(id='synthetic-point', utc='2027-01-10T01:30:00Z',
                  azimuth_deg=90, altitude_deg=12, convention='geometric unrefracted')
    cases = []
    for name in ('supported', 'missing-east', 'expired-access', 'missing-and-expired', 'nearby-pin'):
        records = copy.deepcopy(permission['records'])
        trip = copy.deepcopy(permission['trip'])
        light = copy.deepcopy(lighting)
        supported = name not in ('missing-east', 'missing-and-expired', 'nearby-pin')
        if not supported:
            light['horizon'] = None
        if name in ('expired-access', 'missing-and-expired'):
            records[0]['expiresUtc'] = '2027-01-10T01:00:00Z'
        if name == 'nearby-pin':
            trip['siteId'] = 'unsupported-nearby-pin'
            light = {'name': trip['siteId']}
        access = evaluate_access(trip, records, permission['cutoffUtc'])
        horizon = clearance_interval(12, 8, 10, supported=supported)
        lamps = evaluate(light, 90, 12, permission['cutoffUtc'], target['utc'])
        assert horizon['result'] == ('clear' if supported else 'unknown')
        assert access['status'] == ('accepted' if name in ('supported', 'missing-east') else 'unresolved')
        assert lamps['regional_value'] == (None if name == 'nearby-pin' else 2)
        assert lamps['target_masked'] == (False if supported else None)
        assert access['physical'] == ('unresolved' if name == 'nearby-pin' else 'accepted')
        cases.append(dict(case=name, target=target, horizon=horizon, access=access,
                          lighting=lamps, inputs=dict(trip=trip, records=records)))
    anchors = [site_evidence('stjohns', 47.56, -52.71),
               site_evidence('whitbourne', 47.42, -53.55),
               site_evidence('stjohns', 47.5601, -52.71)]
    assert anchors[0]['terrain_cell']['height_datum'] == 'CGVD2013'
    assert anchors[1]['terrain_cell'] is None
    assert anchors[2]['terrain_cell'] is None and anchors[2]['profile'] is None
    assert all(a['actual_clearance'] == 'unknown' for a in anchors)
    return dict(kind='local synthetic integration, not measured skill', target=target,
                decision_utc=permission['cutoffUtc'], cases=cases, retained_anchor_evidence=anchors,
                panel_evidence='../site-panel/README.md', panel_runtime_retested=False)

if __name__ == '__main__':
    result = compute()
    assert result == compute()
    path = HERE / 'trace.json'
    if '--write' in sys.argv:
        path.write_text(json.dumps(result, indent=2) + '\n')
    else:
        assert result == json.loads(path.read_text()), 'retained trace differs'
    print('PASS: five fixed-target cases, three exact-anchor lookups, deterministic trace')
