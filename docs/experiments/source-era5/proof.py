"""Synthetic role and receipt checks. No network."""
import json
from pathlib import Path
from datetime import datetime

def stamp(s):
    return datetime.fromisoformat(s.replace('Z', '+00:00'))

def select(rows, cutoff, purpose):
    if purpose == 'forecast':
        return []
    return [r for r in rows if r['received'] is not None and
            stamp(r['received']) <= stamp(cutoff) and r['value'] is not None]

def fallback(status, cache, cutoff):
    if status not in ('unavailable', 'over_quota'):
        raise ValueError(status)
    return select(cache, cutoff, 'context')

if not __debug__:
    raise RuntimeError('run without -O')
f = json.loads(Path(__file__).with_name('fixture.json').read_text())
a, b = f['records']
assert select([a, b], f['cutoff'], 'context') == [a]
assert a['value'] == 0.4
assert select([a, b], f['cutoff'], 'forecast') == []
assert select([b], b['received'], 'context') == [b]
assert select([b, a], f['cutoff'], 'context') == [a]
unknown = dict(a, received=None)
assert select([unknown], f['cutoff'], 'context') == []
for status in ('unavailable', 'over_quota'):
    assert fallback(status, [a, b], f['cutoff']) == [a]
    assert fallback(status, [unknown, b], f['cutoff']) == []
print('PASS context, forecast exclusion, cutoff, equality, unknown and fallback')
import runpy
native = runpy.run_path(str(Path(__file__).parent / 'cds/recipes.py'))
samples = json.loads((Path(__file__).parent / 'cds/examples.json').read_text())
success = next(x['value'] for x in samples if x['id']=='results-success')
assert native['asset_metadata'](success)[1] == 128
try:
    native['asset_metadata']({'asset': {'value': {'href':'https://example.invalid/x','file:size':-1,'type':'application/octet-stream'}}})
except ValueError:
    pass
else:
    raise AssertionError('negative size accepted')
assert native['retrieve']({}, 'synthetic.grib')['request'] == {}
assert {x['operationId'] for x in samples} == {'submit','monitor','results'}
print('PASS native results reader and offline SDK plan')
availability = runpy.run_path(str(Path(__file__).parent / 'availability_check.py'))
availability['check'](select)
