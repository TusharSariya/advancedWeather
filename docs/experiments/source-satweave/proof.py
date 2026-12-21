import json
from pathlib import Path
from datetime import datetime
if not __debug__:
    raise RuntimeError('Assertions required')
f = json.loads(Path(__file__).with_name('fixture.json').read_text())
def stamp(v):
    return datetime.fromisoformat(v.replace('Z', '+00:00'))
def select(rows, cutoff):
    chosen = {}
    for r in rows:
        if r['received'] is None or stamp(r['received']) > stamp(cutoff) or r['band'] != f['band'] or r['value'] is None:
            continue
        if r['time'] not in chosen or stamp(r['received']) > stamp(chosen[r['time']]['received']):
            chosen[r['time']] = r
    return [chosen[t] for t in f['times']] if all(t in chosen for t in f['times']) else []
def fallback(status, cache, cutoff):
    assert status in ('unavailable', 'over_quota')
    return select(cache, cutoff)
rows = f['records']
assert [r['id'] for r in select(rows, f['cutoff'])] == ['a', 'b']
assert all(r['band'] == f['band'] for r in select(rows, f['cutoff']))
assert not select(rows[:1]*2, f['cutoff'])
assert not select([dict(r, band='absent') for r in rows], f['cutoff'])
assert not select([dict(r, received=None) for r in rows], f['cutoff'])
late = dict(rows[1], id='revision', value=260, received='2027-01-10T00:10:00Z')
assert select(rows+[late], f['cutoff']) == rows
assert select(rows+[late], late['received'])[-1]['id'] == 'revision'
for status in ('unavailable', 'over_quota'):
    assert fallback(status, rows, f['cutoff']) == rows
    assert not fallback(status, [], f['cutoff'])
print('PASS cadence, bands, cutoff, unknown receipts and fallback')
