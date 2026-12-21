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

# Additional synthetic availability checks. No provider calls.
import csv
from copy import deepcopy
from datetime import datetime, timedelta

ROOT = Path(__file__).parent
KEY = ('source', 'route', 'product_version', 'access')
HEADER = 'source,route,product_version,access,disposition,purpose,reconsideration,checked_utc,evidence'.split(',')
PURPOSE = {'archive':'optical observations', 'calibration':'camera georeferencing',
           'preview':'quantitative historical replay', 'cache':'previously received evidence'}

def validate(original, rows):
    def keys(values):
        result = [tuple(r[k] for k in KEY) for r in values]
        if len(result) != len(set(result)):
            raise ValueError('duplicate key')
        return set(result)
    if keys(original) != keys(rows):
        raise ValueError('route coverage')
    for r in rows:
        if set(r) != set(HEADER) or not all(isinstance(v,str) and v.strip() for v in r.values()):
            raise ValueError('blank or extra column')
        if r['disposition'] not in {'Keep','Historical only','Fallback','Deferred','Rejected'}:
            raise ValueError('disposition')
        if r['purpose'] != PURPOSE[r['route']]:
            raise ValueError('purpose')
        if r['route'] == 'preview' and r['disposition'] != 'Rejected':
            raise ValueError('mutable preview is not quantitative replay')
        datetime.strptime(r['checked_utc'], '%Y-%m-%d')

with (ROOT/'routes.csv').open(newline='') as stream:
    original = list(csv.DictReader(stream))
with (ROOT/'dispositions.csv').open(newline='') as stream:
    reader = csv.DictReader(stream)
    assert reader.fieldnames == HEADER
    rows = list(reader)
validate(original, rows)
validate(original, list(reversed(rows)))
bad = [rows[:-1], rows + [rows[0]]]
for field, value in [('disposition','Ready'), ('purpose','forecast'), ('evidence',' '),
                     ('disposition','Keep'), ('checked_utc','unknown'), ('extra','x')]:
    changed = deepcopy(rows)
    next(r for r in changed if r['route']=='preview')[field] = value
    bad.append(changed)
for changed in bad:
    try:
        validate(original, changed)
    except ValueError:
        pass
    else:
        raise AssertionError('invalid recommendation accepted')

def replay(records, cutoff, site):
    eligible = []
    for record in records:
        if select(record, cutoff) is None or record['site'] != site:
            continue
        receipt = record.get('calibration_received')
        if not receipt or receipt > cutoff or record['end'] > cutoff:
            continue
        age = datetime.fromisoformat(cutoff.replace('Z','+00:00')) - datetime.fromisoformat(record['end'].replace('Z','+00:00'))
        if age > timedelta(minutes=15):
            continue
        eligible.append(record)
    return max(eligible, key=lambda r:r['received'], default=None)

for site in ('St Johns','Whitbourne'):
    early = dict(deepcopy(f), site=site, revision=1, calibration_received='2027-01-09T23:40:00Z')
    late = dict(early, revision=2, received='2027-01-10T00:10:00Z',
                start='2027-01-10T00:05:00Z',end='2027-01-10T00:05:03Z')
    cutoff = '2027-01-10T00:00:00Z'
    assert replay([early,late],cutoff,site) == early
    assert replay([early,late],'2027-01-10T00:10:00Z',site) == late
    for field,value in [('received',None),('received','2027-01-10T00:10:00Z'),
                        ('calibration_received',None),('calibration_received','2027-01-10T00:10:00Z'),
                        ('site','other'),('channel','other'),('camera','other'),
                        ('start','2027-01-09T23:00:00Z')]:
        changed = dict(early, **{field:value})
        if field == 'start':
            changed['end']='2027-01-09T23:00:03Z'
        assert replay([changed],cutoff,site) is None
    assert replay([],cutoff,site) is None
    assert replay([early],cutoff,site) == early
print('PASS route integrity and two-site synthetic receipt, revision, identity and stale context')
