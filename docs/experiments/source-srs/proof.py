"""Synthetic identity and replay proof, offline."""
import json
from pathlib import Path

def select(f, cutoff='2027-01-10T00:00:00Z'):
    if not f or not f.get('received') or f['received'] > cutoff:
        return None
    c = f['calibration']
    if any(c[k] != f[k] for k in ('camera','channel')):
        return None
    if not c['start'] <= f['start'] < f['end'] <= c['end']:
        return None
    return f

f = json.loads((Path(__file__).parent/'fixture.json').read_text())
assert select(f) == f
for c in (dict(f['calibration'],camera='other'),dict(f['calibration'],end='2026-12-01T00:00:00Z')):
    assert select(dict(f,calibration=c)) is None
for receipt in (None,'2027-01-10T00:10:00Z'):
    assert select(dict(f,received=receipt)) is None
assert select(None) is None
assert select(dict(f,end=f['start'])) is None
print('PASS identity, exposure, calibration season, late/unknown receipt and unavailable fallback')
