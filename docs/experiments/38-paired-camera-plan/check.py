"""Local synthetic protocol checks; no network or capture."""
import json
from pathlib import Path
from datetime import datetime

ROOT = Path(__file__).parent

def paired(a, b):
    if any(r['clock_error_seconds'] is None or r['sensor_health'] != 'ok'
           or r['weather_flags'] for r in (a, b)):
        return 'unknown'
    def midpoint(r):
        start, end = (datetime.fromisoformat(r[k]) for k in ('utc_start', 'utc_end'))
        assert end >= start
        return start + (end - start) / 2
    uncertainty = abs((midpoint(a)-midpoint(b)).total_seconds()) + sum(
        r['clock_error_seconds'] for r in (a, b))
    return 'identifiable' if uncertainty <= 2 else 'unknown'

cases = json.loads((ROOT / 'manifest.json').read_text())
for case in cases:
    result = paired(*case['records'])
    assert result == case['expected_pair'], case['case']
    print(case['case'], result)
a, b = cases[0]['records']
assert paired(dict(a, clock_error_seconds=None), b) == 'unknown'
assert paired(dict(a, clock_error_seconds=1.5), b) == 'identifiable'
assert paired(dict(a, clock_error_seconds=1.501), b) == 'unknown'

def capacity(cadence, size):
    daily = 2 * 12 * 3600 / cadence * size
    return daily, daily * 7
assert capacity(60, 2_000_000) == (2_880_000_000, 20_160_000_000)
assert capacity(120, 500_000) == (360_000_000, 2_520_000_000)
assert capacity(30, 8_000_000) == (23_040_000_000, 161_280_000_000)
assert 2 * 720 * 2000 * 90 == 259_200_000
print('PASS: five scenarios, clock boundary/missingness, baseline and sensitivity capacity')
