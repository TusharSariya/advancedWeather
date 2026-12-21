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
bad = json.loads(json.dumps(r['native']))
bad['Stations'][0]['ErrorInTimeSec'] = -2
try:
    read(bad, -52.71, 47.56)
except ValueError:
    pass
else:
    raise AssertionError('negative uncertainty accepted')
print('PASS instant, uncertainty, site, late/unknown receipt, fallback and invalid uncertainty')

# Proposed strict replay gate around the preserved local reader.
import csv
from copy import deepcopy

def replay(records, cutoff, event_id, target):
    eligible = []
    for record in records:
        native = record['native']
        if native.get('Id') != event_id:
            continue
        result = select(record, cutoff)
        if result and result[0] == target and native.get('PredictionUpdated', '') <= cutoff:
            eligible.append(record)
    return max(eligible, key=lambda item: item['received']) if eligible else None

cutoff = '2027-01-10T00:00:00Z'
target = '2027-01-10T02:00:00+00:00'
event_id = r['native']['Id']
late = deepcopy(r)
late.update(received='2027-01-10T00:10:00Z', revision='B')
assert replay([r, late], cutoff, event_id, target) == r
assert replay([r, late], late['received'], event_id, target) == late
for receipt in (None, late['received']):
    assert replay([dict(r, received=receipt)], cutoff, event_id, target) is None
assert replay([r], cutoff, 'different-event', target) is None
stale = deepcopy(r)
stale['native']['Stations'][0]['EventTimeUtc'] = '2027-01-09T02:00:00'
summary = deepcopy(r)
summary['native'].pop('Stations')
for bad_record in (stale, summary):
    assert replay([bad_record], cutoff, event_id, target) is None

KEY = ('source', 'route', 'product_version', 'access')
HEADER = list(KEY) + ['disposition', 'purpose', 'reconsideration', 'checked_utc', 'evidence']
PURPOSE = {'My Events': 'announced-station timing', 'Desktop feeds': 'automated feed ingestion',
           'Occult export': 'local path calculation', 'published lists': 'event discovery'}
with (p/'routes.csv').open(newline='') as f:
    original = list(csv.DictReader(f))
with (p/'dispositions.csv').open(newline='') as f:
    reader = csv.DictReader(f)
    assert reader.fieldnames == HEADER
    proposed = list(reader)

def validate(rows):
    keys = [tuple(row[k] for k in KEY) for row in rows]
    if len(keys) != len(set(keys)) or set(keys) != {tuple(row[k] for k in KEY) for row in original}:
        raise ValueError('route parity')
    for row in rows:
        if set(row) != set(HEADER) or not all(isinstance(v, str) and v.strip() for v in row.values()):
            raise ValueError('blank or extra field')
        if row['disposition'] not in {'Keep', 'Historical only', 'Fallback', 'Deferred', 'Rejected'}:
            raise ValueError('disposition')
        if row['purpose'] != PURPOSE[row['route']]:
            raise ValueError('route purpose')
        if row['checked_utc'] != '2026-12-21':
            raise ValueError('audit date')
validate(proposed)
validate(list(reversed(proposed)))
invalid = [proposed[:-1], proposed + [proposed[0]]]
for field, value in [('disposition', 'Supported'), ('purpose', 'all-site timing'), ('evidence', ''), ('checked_utc', '')]:
    changed = deepcopy(proposed)
    next(row for row in changed if row['route'] == 'published lists')[field] = value
    invalid.append(changed)
for rows in invalid:
    try:
        validate(rows)
    except ValueError:
        pass
    else:
        raise AssertionError('invalid recommendation accepted')
print('PASS route integrity and event-specific replay including summary and stale input rejection')


def choose(status, primary, cache):
    if status not in {'ok', 'unavailable', 'over_quota'}:
        raise ValueError('unknown primary status')
    if status == 'ok':
        candidate = replay([primary], cutoff, event_id, target) if primary else None
        if candidate:
            return 'primary', candidate, 'ok'
    candidate = replay(cache, cutoff, event_id, target)
    return ('cache' if candidate else 'abstain'), candidate, status

assert choose('ok', r, []) == ('primary', r, 'ok')
for failure in ('unavailable', 'over_quota'):
    assert choose(failure, r, [r]) == ('cache', r, failure)
    assert choose(failure, r, []) == ('abstain', None, failure)
    for unusable in (late, stale, summary, dict(r, received=None)):
        assert choose(failure, r, [unusable]) == ('abstain', None, failure)
    wrong = deepcopy(r)
    wrong['native']['Id'] = 'different-event'
    assert choose(failure, r, [wrong]) == ('abstain', None, failure)
try:
    choose('unrecognized', r, [r])
except ValueError:
    pass
else:
    raise AssertionError('unknown status accepted')
print('PASS primary status controls cache fallback or abstention with preserved reason')
