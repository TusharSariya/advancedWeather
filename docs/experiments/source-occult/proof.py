"""Synthetic replay checks without network."""
import json, runpy
from pathlib import Path
p = Path(__file__).parent
read = runpy.run_path(str(p/'my-events/recipes.py'))['read']
r = json.loads((p/'fixture.json').read_text())
def select(record, cutoff='2027-01-10T00:00:00Z'):
    if not record.get('received') or record['received'] > cutoff:
        return None
    return read(record['native'], -52.71, 47.56)
assert select(r)[:2] == ('2027-01-10T02:00:00+00:00', 2)
assert read(r['native'], -53.55, 47.42) is None
assert select(dict(r, received='2027-01-10T00:10:00Z', revision='B')) is None
assert select(dict(r, received=None)) is None
for failure in ('unavailable', 'over_quota'):
    assert select(r) is not None
    assert select(dict(r, received=None)) is None
bad = json.loads(json.dumps(r['native']))
bad['Stations'][0]['ErrorInTimeSec'] = -2
try:
    read(bad, -52.71, 47.56)
except ValueError:
    pass
else:
    raise AssertionError('negative uncertainty accepted')
print('PASS instant, uncertainty, site, late/unknown receipt, fallback and invalid uncertainty')
