"""Synthetic selection policy, offline."""
import json
from pathlib import Path
from datetime import datetime
if not __debug__:
    raise RuntimeError("Assertions required")
F = json.loads(Path(__file__).with_name('fixture.json').read_text())
def stamp(t):
    return datetime.fromisoformat(t.replace('Z', '+00:00'))
def select(rows, cutoff, role):
    unique = {}
    for r in rows:
        if r['received'] is None or stamp(r['received']) > stamp(cutoff) or r['role'] != role or r['quality'] != 'valid':
            continue
        key = tuple(r[k] for k in ('platform','product','band','scan','version','content'))
        unique.setdefault(key, r)
    return list(unique.values())
def fallback(status, rows, cutoff, role):
    if status not in ('unavailable','over_quota'):
        raise ValueError(status)
    return select(rows,cutoff,role)
a=F['record']
cut=F['cutoff']
mirror=dict(a,route='mirror')
band=dict(a,band='C14')
late=dict(a,version='fixture-v2',received='2027-01-10T00:10:00Z')
assert len(select([a,mirror],cut,'radiance'))==1
assert len(select([a,band],cut,'radiance'))==2
assert select([late],cut,'radiance')==[]
assert select([late],late['received'],'radiance')==[late]
assert select([dict(a,received=None)],cut,'radiance')==[]
assert select([dict(a,role='RGB')],cut,'optical_depth')==[]
assert select([dict(a,quality='missing')],cut,'radiance')==[]
for status in ('unavailable','over_quota'):
    assert fallback(status,[a,late],cut,'radiance')==[a]
    assert fallback(status,[mirror],cut,'optical_depth')==[]
print('PASS mirror, band, cutoff, equality, unknown, quality, RGB and fallback')
